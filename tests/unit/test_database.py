import multiprocessing
import sqlite3

import pytest

from tests.helpers import load_service

db_module = load_service("database")


@pytest.fixture()
def db_path(tmp_path):
    return str(tmp_path / "catalog.db")


@pytest.fixture()
def client(db_path):
    app = db_module.create_app({"DB_PATH": db_path, "SEED_DATA": True, "POD_NAME": "db-0"})
    app.testing = True
    return app.test_client()


def count_rows(db_path):
    with sqlite3.connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]


def test_seed_runs_once(db_path):
    db_module.init_db(db_path, seed=True)
    db_module.init_db(db_path, seed=True)
    assert count_rows(db_path) == len(db_module.SEED_PRODUCTS)


def test_seed_can_be_disabled(db_path):
    db_module.init_db(db_path, seed=False)
    assert count_rows(db_path) == 0


def _init_worker(path):
    db_module.init_db(path, seed=True)


def test_concurrent_init_does_not_duplicate_seed(db_path):
    # Several gunicorn workers start at the same time in a real pod.
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=_init_worker, args=(db_path,)) for _ in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=30)
        assert p.exitcode == 0
    assert count_rows(db_path) == len(db_module.SEED_PRODUCTS)


def test_health_and_readiness(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}
    assert client.get("/readyz").status_code == 200


def test_readiness_fails_when_table_missing(client, db_path):
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE products")
    resp = client.get("/readyz")
    assert resp.status_code == 503


def test_list_products(client):
    resp = client.get("/products")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["count"] == len(db_module.SEED_PRODUCTS)
    assert body["served_by"] == "db-0"
    first = body["products"][0]
    assert first == {"id": 1, "name": "Product A", "price": 29.99, "created_at": first["created_at"]}


@pytest.mark.parametrize("limit", ["0", "201", "-5", "abc", "", "2.5", "+5", "1e1", "²", "9" * 5000])
def test_list_products_rejects_bad_limit(client, limit):
    # "abc", "" and "2.5" used to be silently replaced by the default of 50.
    assert client.get("/products", query_string={"limit": limit}).status_code == 400


def test_list_products_limit(client):
    assert client.get("/products?limit=2").get_json()["count"] == 2


def test_get_product_found_and_missing(client):
    assert client.get("/products/2").get_json()["name"] == "Product B"
    resp = client.get("/products/9999")
    assert resp.status_code == 404
    assert "not found" in resp.get_json()["error"]


def test_create_product_persists(client, db_path):
    resp = client.post("/products", json={"name": "  Laptop stand ", "price": "1499.50"})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["name"] == "Laptop stand"
    assert body["price"] == 1499.5
    assert resp.headers["Location"] == f"/products/{body['id']}"
    assert count_rows(db_path) == len(db_module.SEED_PRODUCTS) + 1


@pytest.mark.parametrize(
    "payload, message",
    [
        ({"price": 10}, "name is required"),
        ({"name": "   ", "price": 10}, "name is required"),
        ({"name": "x" * 101, "price": 10}, "at most 100"),
        ({"name": "A", "price": "abc"}, "must be a number"),
        ({"name": "A", "price": True}, "must be a number"),
        ({"name": "A", "price": None}, "must be a number"),
        ({"name": "A", "price": 0}, "greater than 0"),
        ({"name": "A", "price": -3}, "greater than 0"),
        ({"name": "A", "price": 1000001}, "at most 1000000"),
        ({"name": "A", "price": 1.005}, "2 decimal places"),
        ({"name": "A", "price": "NaN"}, "must be a number"),
        ({"name": "A", "price": "Infinity"}, "must be a number"),
        # Text prices must be plain ASCII decimals (Decimal() alone accepted all of these).
        ({"name": "A", "price": "1e2"}, "must be a number"),
        ({"name": "A", "price": "1_000"}, "must be a number"),
        ({"name": "A", "price": "\u0661\u0662"}, "must be a number"),  # Arabic-Indic "12"
        ({"name": "A", "price": "\u0967\u0968"}, "must be a number"),  # Devanagari "12"
        ({"name": "A", "price": "12,50"}, "must be a number"),
        ({"name": "A", "price": ".5"}, "must be a number"),
        ({"name": "A", "price": "1 000"}, "must be a number"),
        ({"name": "A", "price": "12.505"}, "must be a number"),
        ({"name": "A", "price": "-1"}, "greater than 0"),
        ({"name": "A", "price": "+5"}, "must be a number"),
        # Control characters and lone surrogates used to crash inside SQLite (HTTP 500).
        ({"name": "\x00hidden", "price": 5}, "control characters"),
        ({"name": "tab\tname", "price": 5}, "control characters"),
        ({"name": "line\nbreak", "price": 5}, "control characters"),
        ({"name": "bad\ud800", "price": 5}, "control characters"),
    ],
)
def test_create_product_validation(client, payload, message):
    resp = client.post("/products", json=payload)
    assert resp.status_code == 400
    assert any(message in d for d in resp.get_json()["details"])


@pytest.mark.parametrize(
    "price, cents",
    [(" 12.50 ", 1250), ("7", 700), ("0.01", 1), ("1000000", 100000000), (19.99, 1999), (5, 500)],
)
def test_create_product_accepts_plain_prices(client, db_path, price, cents):
    resp = client.post("/products", json={"name": "Valid", "price": price})
    assert resp.status_code == 201
    with sqlite3.connect(db_path) as conn:
        stored = conn.execute(
            "SELECT price_cents FROM products WHERE id = ?", (resp.get_json()["id"],)
        ).fetchone()
    assert stored[0] == cents


def test_create_product_keeps_unicode_names(client):
    resp = client.post("/products", json={"name": "  Caf\u00e9 \U0001f600  ", "price": "3.50"})
    assert resp.status_code == 201
    assert resp.get_json()["name"] == "Caf\u00e9 \U0001f600"


def test_create_product_requires_json(client):
    resp = client.post("/products", data="name=A&price=1")
    assert resp.status_code == 415


def test_create_product_rejects_non_object(client):
    resp = client.post("/products", json=["not", "an", "object"])
    assert resp.status_code == 400


def test_payload_too_large(client):
    resp = client.post("/products", json={"name": "A" * 20000, "price": 1})
    assert resp.status_code == 413


def test_legacy_query_endpoint(client):
    records = client.get("/query").get_json()["records"]
    assert records[0] == {"id": 1, "name": "Product A", "price": 29.99}


def test_unknown_route_returns_json(client):
    resp = client.get("/nope")
    assert resp.status_code == 404
    assert "error" in resp.get_json()
