"""Backend API service.

Business-logic tier between the frontend and the data service. Two
deployments of this same image run side by side for canary releases:

* VERSION=v1 - stable behaviour
* VERSION=v2 - adds a price "summary" block to product listings (the new feature)

FAILURE_RATE (0.0-1.0) makes a share of API requests fail with HTTP 500 so a
bad release can be demonstrated and rolled back safely.
"""

from __future__ import annotations

import logging
import os
import random
import threading

import requests
from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

LOG = logging.getLogger("backend")

# Headers that must be copied from the incoming request to outgoing calls so
# Envoy/Jaeger can join the spans of one request into a single trace.
# List from the Istio distributed-tracing documentation.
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
    """One pooled HTTP session per worker thread."""
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        _thread_local.session = session
    return session


def trace_headers() -> dict[str, str]:
    return {h: request.headers[h] for h in TRACE_HEADERS if h in request.headers}


def price_summary(products: list[dict]) -> dict:
    prices = [p["price"] for p in products if isinstance(p.get("price"), (int, float))]
    if not prices:
        return {"count": 0, "average_price": None, "min_price": None, "max_price": None}
    return {
        "count": len(prices),
        "average_price": round(sum(prices) / len(prices), 2),
        "min_price": min(prices),
        "max_price": max(prices),
    }


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        DATABASE_URL=os.getenv("DATABASE_URL", "http://database:8080").rstrip("/"),
        VERSION=os.getenv("VERSION", "v1"),
        POD_NAME=os.getenv("POD_NAME") or os.getenv("HOSTNAME", "local"),
        CONNECT_TIMEOUT=_float_env("CONNECT_TIMEOUT_SECONDS", 2.0),
        READ_TIMEOUT=_float_env("READ_TIMEOUT_SECONDS", 5.0),
        FAILURE_RATE=min(max(_float_env("FAILURE_RATE", 0.0), 0.0), 1.0),
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if config:
        app.config.update(config)
    rng = random.Random()

    def call_database(method: str, path: str, **kwargs) -> requests.Response:
        return _session().request(
            method,
            f"{app.config['DATABASE_URL']}{path}",
            headers=trace_headers(),
            timeout=(app.config["CONNECT_TIMEOUT"], app.config["READ_TIMEOUT"]),
            **kwargs,
        )

    def downstream_error(exc: requests.RequestException):
        LOG.warning("database call failed: %s", exc)
        return jsonify(error="database unavailable", version=app.config["VERSION"]), 503

    @app.before_request
    def inject_failure():
        if request.path.startswith("/api/") and app.config["FAILURE_RATE"] > 0:
            if rng.random() < app.config["FAILURE_RATE"]:
                return jsonify(error="injected failure (FAILURE_RATE)", version=app.config["VERSION"]), 500
        return None

    @app.after_request
    def add_version_header(response):
        response.headers["X-Backend-Version"] = app.config["VERSION"]
        response.headers["X-Backend-Pod"] = app.config["POD_NAME"]
        return response

    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok")

    @app.get("/readyz")
    def readyz():
        # Readiness only reflects this process. Checking the database here
        # would make every backend pod "unready" during a database blip and
        # turn a partial outage into a total one.
        return jsonify(status="ready")

    def product_listing():
        try:
            resp = call_database("GET", "/products", params={"limit": 200})
        except requests.RequestException as exc:
            return downstream_error(exc)
        if resp.status_code >= 500:
            return jsonify(error="database error", status=resp.status_code), 502
        if resp.status_code != 200:
            return jsonify(error="unexpected database response", status=resp.status_code), 502
        try:
            data = resp.json()
            products = data["products"]
        except (ValueError, KeyError, TypeError):
            return jsonify(error="invalid database response"), 502

        body = {
            "service": "backend",
            "version": app.config["VERSION"],
            "pod": app.config["POD_NAME"],
            "database_pod": data.get("served_by"),
            "count": len(products),
            "products": products,
        }
        if app.config["VERSION"] == "v2":
            body["summary"] = price_summary(products)
        return jsonify(body)

    @app.get("/api/products")
    def list_products():
        return product_listing()

    @app.get("/api/data")
    def legacy_data():
        """Kept for compatibility with the original recipe's /api/data endpoint."""
        return product_listing()

    @app.post("/api/products")
    def create_product():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="request body must be a JSON object"), 400
        try:
            resp = call_database("POST", "/products", json=payload)
        except requests.RequestException as exc:
            return downstream_error(exc)
        if resp.status_code >= 500:
            return jsonify(error="database error", status=resp.status_code), 502
        try:
            body = resp.json()
        except ValueError:
            return jsonify(error="invalid database response"), 502
        # 201 Created and 4xx validation errors are passed through unchanged.
        return jsonify(body), resp.status_code

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException):
        return jsonify(error=exc.description or exc.name), exc.code

    return app
