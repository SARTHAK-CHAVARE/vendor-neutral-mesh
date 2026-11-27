import requests
import responses

from tests.helpers import load_service

frontend = load_service("frontend")
BACKEND = "http://backend.test:8080"
CATALOGUE = {
    "service": "backend",
    "version": "v1",
    "pod": "backend-pod-1",
    "database_pod": "database-0",
    "count": 1,
    "products": [{"id": 1, "name": "Product A", "price": 29.99}],
}


def make_client():
    app = frontend.create_app({"BACKEND_URL": BACKEND, "POD_NAME": "frontend-pod"})
    app.testing = True
    return app.test_client()


def mock_catalogue(status=200, body=None):
    responses.add(
        responses.GET, f"{BACKEND}/api/products", json=body if body is not None else CATALOGUE, status=status
    )


@responses.activate
def test_index_shows_products_and_serving_pods():
    mock_catalogue()
    resp = make_client().get("/")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Product A" in html
    assert "Backend v1" in html
    assert "backend-pod-1" in html
    assert "frontend-pod" in html


@responses.activate
def test_index_shows_v2_summary():
    body = dict(
        CATALOGUE,
        version="v2",
        summary={"count": 1, "average_price": 29.99, "min_price": 29.99, "max_price": 29.99},
    )
    mock_catalogue(body=body)
    html = make_client().get("/").get_data(as_text=True)
    assert "New in v2" in html


@responses.activate
def test_product_names_are_html_escaped():
    body = dict(CATALOGUE, products=[{"id": 1, "name": "<script>alert(1)</script>", "price": 1.0}])
    mock_catalogue(body=body)
    html = make_client().get("/").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


@responses.activate
def test_backend_down_renders_error_page_with_503():
    responses.add(responses.GET, f"{BACKEND}/api/products", body=requests.ConnectionError("down"))
    resp = make_client().get("/")
    assert resp.status_code == 503
    assert "backend service is unavailable" in resp.get_data(as_text=True)


@responses.activate
def test_backend_error_renders_502():
    mock_catalogue(status=500, body={"error": "x"})
    assert make_client().get("/").status_code == 502


@responses.activate
def test_api_info_reports_versions():
    mock_catalogue()
    body = make_client().get("/api/info").get_json()
    assert body == {
        "frontend_pod": "frontend-pod",
        "backend_version": "v1",
        "backend_pod": "backend-pod-1",
        "product_count": 1,
        "has_summary": False,
    }


@responses.activate
def test_api_info_error_is_json():
    mock_catalogue(status=503, body={"error": "database unavailable"})
    resp = make_client().get("/api/info")
    assert resp.status_code == 502
    assert resp.get_json()["frontend_pod"] == "frontend-pod"


@responses.activate
def test_add_product_redirects_after_success():
    responses.add(responses.POST, f"{BACKEND}/api/products", json={"id": 7}, status=201)
    resp = make_client().post("/products", data={"name": "Desk lamp", "price": "799"})
    assert resp.status_code == 303
    assert resp.headers["Location"].endswith("/?added=1")
    sent = responses.calls[0].request
    assert sent.body == b'{"name": "Desk lamp", "price": "799"}'


@responses.activate
def test_add_product_shows_validation_errors():
    responses.add(
        responses.POST,
        f"{BACKEND}/api/products",
        json={"error": "validation failed", "details": ["price must be a number"]},
        status=400,
    )
    mock_catalogue()
    resp = make_client().post("/products", data={"name": "Lamp", "price": "abc"})
    html = resp.get_data(as_text=True)
    assert resp.status_code == 400
    assert "price must be a number" in html
    assert 'value="Lamp"' in html  # form keeps what the user typed


@responses.activate
def test_add_product_backend_down():
    responses.add(responses.POST, f"{BACKEND}/api/products", body=requests.ConnectionError("down"))
    responses.add(responses.GET, f"{BACKEND}/api/products", body=requests.ConnectionError("down"))
    assert make_client().post("/products", data={"name": "A", "price": "1"}).status_code == 503


@responses.activate
def test_security_headers():
    mock_catalogue()
    headers = make_client().get("/").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in headers["Content-Security-Policy"]


@responses.activate
def test_trace_headers_forwarded_to_backend():
    mock_catalogue()
    make_client().get("/api/info", headers={"x-b3-traceid": "t1", "x-request-id": "r1"})
    sent = responses.calls[0].request.headers
    assert sent["x-b3-traceid"] == "t1"
    assert sent["x-request-id"] == "r1"


def test_static_css_served():
    assert make_client().get("/static/style.css").status_code == 200
