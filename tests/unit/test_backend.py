import pytest
import requests
import responses

from tests.helpers import load_service

backend = load_service("backend")
DB = "http://db.test:8080"
PRODUCTS = [
    {"id": 1, "name": "Product A", "price": 29.99, "created_at": "2026-01-01T00:00:00Z"},
    {"id": 2, "name": "Product B", "price": 39.99, "created_at": "2026-01-01T00:00:00Z"},
]


def make_client(**config):
    base = {"DATABASE_URL": DB, "VERSION": "v1", "POD_NAME": "backend-pod", "FAILURE_RATE": 0.0}
    base.update(config)
    app = backend.create_app(base)
    app.testing = True
    return app.test_client()


def mock_products(status=200, body=None):
    responses.add(
        responses.GET,
        f"{DB}/products",
        json=body if body is not None else {"products": PRODUCTS, "count": 2, "served_by": "db-0"},
        status=status,
    )


@responses.activate
def test_v1_lists_products_without_summary():
    mock_products()
    resp = make_client().get("/api/products")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["version"] == "v1"
    assert body["pod"] == "backend-pod"
    assert body["database_pod"] == "db-0"
    assert body["count"] == 2
    assert "summary" not in body
    assert resp.headers["X-Backend-Version"] == "v1"


@responses.activate
def test_v2_adds_price_summary():
    mock_products()
    body = make_client(VERSION="v2").get("/api/products").get_json()
    assert body["summary"] == {"count": 2, "average_price": 34.99, "min_price": 29.99, "max_price": 39.99}


def test_price_summary_handles_empty_list():
    assert backend.price_summary([])["average_price"] is None


@responses.activate
def test_legacy_api_data_alias():
    mock_products()
    assert make_client().get("/api/data").get_json()["count"] == 2


@responses.activate
def test_trace_headers_are_forwarded_to_database():
    mock_products()
    make_client().get(
        "/api/products",
        headers={"x-request-id": "req-123", "traceparent": "00-abc-def-01", "x-unrelated": "no"},
    )
    sent = responses.calls[0].request.headers
    assert sent["x-request-id"] == "req-123"
    assert sent["traceparent"] == "00-abc-def-01"
    assert "x-unrelated" not in sent


@responses.activate
def test_database_connection_error_returns_503():
    responses.add(responses.GET, f"{DB}/products", body=requests.ConnectionError("refused"))
    resp = make_client().get("/api/products")
    assert resp.status_code == 503
    assert resp.get_json()["error"] == "database unavailable"


@responses.activate
def test_database_timeout_returns_503():
    responses.add(responses.GET, f"{DB}/products", body=requests.Timeout("slow"))
    assert make_client().get("/api/products").status_code == 503


@responses.activate
def test_database_5xx_returns_502():
    mock_products(status=500, body={"error": "boom"})
    assert make_client().get("/api/products").status_code == 502


@responses.activate
def test_invalid_database_body_returns_502():
    responses.add(responses.GET, f"{DB}/products", body="not json", status=200)
    assert make_client().get("/api/products").status_code == 502


@responses.activate
def test_failure_injection_only_affects_api_routes():
    client = make_client(FAILURE_RATE=1.0)
    resp = client.get("/api/products")
    assert resp.status_code == 500
    assert "injected failure" in resp.get_json()["error"]
    assert client.get("/healthz").status_code == 200
    assert len(responses.calls) == 0  # failed before calling the database


@responses.activate
def test_create_product_passes_through_created():
    responses.add(responses.POST, f"{DB}/products", json={"id": 9, "name": "X", "price": 1.0}, status=201)
    resp = make_client().post("/api/products", json={"name": "X", "price": 1})
    assert resp.status_code == 201
    assert resp.get_json()["id"] == 9


@responses.activate
def test_create_product_passes_through_validation_errors():
    responses.add(
        responses.POST, f"{DB}/products", json={"error": "validation failed", "details": ["bad"]}, status=400
    )
    resp = make_client().post("/api/products", json={"name": ""})
    assert resp.status_code == 400
    assert resp.get_json()["details"] == ["bad"]


@pytest.mark.parametrize("body", [None, "[1, 2]", '"text"'])
def test_create_product_rejects_non_object(body):
    resp = make_client().post("/api/products", data=body, content_type="application/json")
    assert resp.status_code == 400


@responses.activate
def test_create_product_database_down_returns_503():
    responses.add(responses.POST, f"{DB}/products", body=requests.ConnectionError("down"))
    assert make_client().post("/api/products", json={"name": "X", "price": 1}).status_code == 503


def test_readiness_does_not_depend_on_database():
    # No mocked database at all: readiness must still pass.
    assert make_client().get("/readyz").status_code == 200
