"""Integration tests: the three real services talking over real HTTP.

Each service runs in its own gunicorn process (the same server and config the
container uses), wired together with environment variables exactly like the
Kubernetes manifests. No mocks.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
import requests

REPO = Path(__file__).resolve().parents[2]
GUNICORN = shutil.which("gunicorn", path=str(Path(sys.executable).parent)) or shutil.which("gunicorn")

pytestmark = pytest.mark.skipif(GUNICORN is None, reason="gunicorn is not installed")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Service:
    def __init__(self, name: str, env: dict[str, str], log_dir: Path):
        self.name = name
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.env = {**os.environ, **env, "PORT": str(self.port), "GUNICORN_WORKERS": "1"}
        self.log_path = log_dir / f"{name}.log"
        self.proc: subprocess.Popen | None = None

    def start(self) -> Service:
        log = open(self.log_path, "ab")  # noqa: SIM115 - closed with the process
        self.proc = subprocess.Popen(
            [
                GUNICORN,
                "--config",
                "gunicorn.conf.py",
                "--bind",
                f"127.0.0.1:{self.port}",
                "app:create_app()",
            ],
            cwd=REPO / "services" / self.name.split("-")[0],
            env=self.env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                if requests.get(f"{self.url}/healthz", timeout=1).status_code == 200:
                    return self
            except requests.RequestException:
                pass
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)
        raise RuntimeError(f"{self.name} did not start; log:\n{self.log_path.read_text()}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=15)

    def log(self) -> str:
        return self.log_path.read_text(errors="replace")


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    work = tmp_path_factory.mktemp("chain")
    db_path = str(work / "catalog.db")
    database = Service("database", {"DB_PATH": db_path, "POD_NAME": "database-0"}, work).start()
    backend = Service(
        "backend", {"DATABASE_URL": database.url, "VERSION": "v1", "POD_NAME": "backend-v1-a"}, work
    ).start()
    backend_v2 = Service(
        "backend-v2", {"DATABASE_URL": database.url, "VERSION": "v2", "POD_NAME": "backend-v2-a"}, work
    ).start()
    frontend = Service("frontend", {"BACKEND_URL": backend.url, "POD_NAME": "frontend-a"}, work).start()
    services = {
        "database": database,
        "backend": backend,
        "backend_v2": backend_v2,
        "frontend": frontend,
        "db_path": db_path,
        "work": work,
    }
    yield services
    for key in ("frontend", "backend_v2", "backend", "database"):
        services[key].stop()


def restart_database(stack) -> Service:
    """Start a fresh data-service process on the same port and database file."""
    old = stack["database"]
    old.stop()
    new = Service("database", {"DB_PATH": stack["db_path"], "POD_NAME": "database-0"}, stack["work"])
    new.port, new.url = old.port, old.url  # the backend keeps using the same URL
    new.env["PORT"] = str(new.port)
    stack["database"] = new.start()
    return new


def test_full_chain_renders_products(stack):
    resp = requests.get(stack["frontend"].url, timeout=10)
    assert resp.status_code == 200
    assert "Product A" in resp.text
    assert "Backend v1" in resp.text
    assert "backend-v1-a" in resp.text
    assert "database-0" in resp.text


def test_api_info_through_chain(stack):
    info = requests.get(f"{stack['frontend'].url}/api/info", timeout=10).json()
    assert info["backend_version"] == "v1"
    assert info["backend_pod"] == "backend-v1-a"
    assert info["has_summary"] is False


def test_add_product_end_to_end(stack):
    name = f"integration-{uuid.uuid4().hex[:8]}"
    resp = requests.post(
        f"{stack['frontend'].url}/products",
        data={"name": name, "price": "19.99"},
        allow_redirects=False,
        timeout=10,
    )
    assert resp.status_code == 303
    page = requests.get(stack["frontend"].url, timeout=10).text
    assert name in page


def test_validation_error_end_to_end(stack):
    resp = requests.post(f"{stack['frontend'].url}/products", data={"name": "x", "price": "-1"}, timeout=10)
    assert resp.status_code == 400
    assert "greater than 0" in resp.text


def test_v2_backend_adds_summary_from_real_data(stack):
    body = requests.get(f"{stack['backend_v2'].url}/api/products", timeout=10).json()
    assert body["version"] == "v2"
    assert body["summary"]["count"] == body["count"]
    prices = [p["price"] for p in body["products"]]
    assert body["summary"]["max_price"] == max(prices)


def test_request_id_reaches_the_database(stack):
    """The x-request-id sent to the frontend must show up in the data service's access log.

    This proves the trace headers are propagated hop by hop, which is what lets
    Jaeger stitch the three services into one trace inside the mesh.
    """
    request_id = f"it-{uuid.uuid4().hex}"
    requests.get(f"{stack['frontend'].url}/api/info", headers={"x-request-id": request_id}, timeout=10)
    deadline = time.time() + 5
    while time.time() < deadline and request_id not in stack["database"].log():
        time.sleep(0.1)
    assert f"req_id={request_id}" in stack["backend"].log()
    assert f"req_id={request_id}" in stack["database"].log()


def test_data_survives_database_restart(stack):
    name = f"persist-{uuid.uuid4().hex[:8]}"
    created = requests.post(f"{stack['database'].url}/products", json={"name": name, "price": 5}, timeout=10)
    assert created.status_code == 201
    restarted = restart_database(stack)
    names = [
        p["name"] for p in requests.get(f"{restarted.url}/products?limit=200", timeout=10).json()["products"]
    ]
    assert name in names


def test_database_outage_is_handled_gracefully(stack):
    stack["database"].stop()
    try:
        page = requests.get(stack["frontend"].url, timeout=15)
        assert page.status_code == 502
        assert "backend returned HTTP 503" in page.text
        api = requests.get(f"{stack['backend'].url}/api/products", timeout=15)
        assert api.status_code == 503
        # Readiness of the backend is unaffected, so Kubernetes keeps it in service.
        assert requests.get(f"{stack['backend'].url}/readyz", timeout=5).status_code == 200
    finally:
        restart_database(stack)
    assert requests.get(f"{stack['frontend'].url}/api/info", timeout=10).status_code == 200
