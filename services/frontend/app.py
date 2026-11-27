"""Frontend web service.

Renders the product catalogue page and shows which backend version and pod
served each request, so canary traffic shifts are visible in the browser.
Also exposes /api/info, a small JSON endpoint used by scripts and k6 to count
how traffic is split between backend versions.
"""

from __future__ import annotations

import logging
import os
import threading

import requests
from flask import Flask, jsonify, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException

LOG = logging.getLogger("frontend")

# Same list as the backend: forward these so one request forms one trace.
TRACE_HEADERS = (
    "x-request-id",
    "traceparent",
    "tracestate",
    "x-b3-traceid",
    "x-b3-spanid",
    "x-b3-parentspanid",
    "x-b3-sampled",
    "x-b3-flags",
    "b3",
    "x-ot-span-context",
    "x-cloud-trace-context",
    "grpc-trace-bin",
)

_thread_local = threading.local()


def _session() -> requests.Session:
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        _thread_local.session = session
    return session


def trace_headers() -> dict[str, str]:
    return {h: request.headers[h] for h in TRACE_HEADERS if h in request.headers}


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


class BackendError(Exception):
    """The backend could not be reached or returned an unusable answer."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.message = message
        self.status = status


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        BACKEND_URL=os.getenv("BACKEND_URL", "http://backend:8080").rstrip("/"),
        POD_NAME=os.getenv("POD_NAME") or os.getenv("HOSTNAME", "local"),
        CONNECT_TIMEOUT=_float_env("CONNECT_TIMEOUT_SECONDS", 2.0),
        READ_TIMEOUT=_float_env("READ_TIMEOUT_SECONDS", 8.0),
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if config:
        app.config.update(config)

    def call_backend(method: str, path: str, **kwargs) -> requests.Response:
        try:
            return _session().request(
                method,
                f"{app.config['BACKEND_URL']}{path}",
                headers=trace_headers(),
                timeout=(app.config["CONNECT_TIMEOUT"], app.config["READ_TIMEOUT"]),
                **kwargs,
            )
        except requests.RequestException as exc:
            LOG.warning("backend call failed: %s", exc)
            raise BackendError("The backend service is unavailable.", 503) from exc

    def fetch_catalogue() -> dict:
        resp = call_backend("GET", "/api/products")
        if resp.status_code != 200:
            raise BackendError(f"The backend returned HTTP {resp.status_code}.", 502)
        try:
            data = resp.json()
            data["products"]  # noqa: B018 - validate shape
        except (ValueError, KeyError, TypeError) as exc:
            raise BackendError("The backend returned an invalid response.", 502) from exc
        return data

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        return response

    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok")

    @app.get("/readyz")
    def readyz():
        return jsonify(status="ready")

    def render_page(status: int = 200, form_errors=None, form_values=None):
        context = {
            "frontend_pod": app.config["POD_NAME"],
            "catalogue": None,
            "error": None,
            "form_errors": form_errors or [],
            "form_values": form_values or {},
            "added": request.args.get("added") == "1",
        }
        try:
            context["catalogue"] = fetch_catalogue()
        except BackendError as exc:
            context["error"] = exc.message
            status = exc.status if status == 200 else status
        return render_template("index.html", **context), status

    @app.get("/")
    def index():
        return render_page()

    @app.post("/products")
    def add_product():
        name = request.form.get("name", "")
        price = request.form.get("price", "")
        try:
            resp = call_backend("POST", "/api/products", json={"name": name, "price": price})
        except BackendError as exc:
            return render_page(
                status=exc.status, form_errors=[exc.message], form_values={"name": name, "price": price}
            )
        if resp.status_code == 201:
            # Post/Redirect/Get: a browser refresh will not submit the form twice.
            return redirect(url_for("index", added=1), code=303)
        try:
            body = resp.json()
            details = body.get("details") or [body.get("error", "Request failed")]
        except (ValueError, AttributeError):
            details = [f"The backend returned HTTP {resp.status_code}."]
        status = 400 if 400 <= resp.status_code < 500 else 502
        return render_page(status=status, form_errors=details, form_values={"name": name, "price": price})

    @app.get("/api/info")
    def info():
        """Which frontend pod, backend version and backend pod served this request."""
        try:
            data = fetch_catalogue()
        except BackendError as exc:
            return jsonify(error=exc.message, frontend_pod=app.config["POD_NAME"]), exc.status
        return jsonify(
            frontend_pod=app.config["POD_NAME"],
            backend_version=data.get("version"),
            backend_pod=data.get("pod"),
            product_count=data.get("count"),
            has_summary="summary" in data,
        )

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify(error=exc.description or exc.name), exc.code
        return exc

    return app
