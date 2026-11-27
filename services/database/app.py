"""Data service ("database" tier).

Owns a SQLite database stored on a persistent volume and exposes it over a
small JSON HTTP API. Only the backend talks to this service.

Replaces the original recipe's hard-coded Flask stub on port 5432, which
returned the same two records on every call and stored nothing.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import unicodedata
from decimal import Decimal, InvalidOperation

from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException

LOG = logging.getLogger("database")

# Sample seed data. The first two rows are the records from the original recipe.
SEED_PRODUCTS = [
    ("Product A", 2999),
    ("Product B", 3999),
    ("Mechanical keyboard", 459900),
    ("USB-C hub", 189900),
    ("Noise-cancelling headphones", 1299900),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""

MAX_NAME_LENGTH = 100
MAX_PRICE = Decimal("1000000")  # upper bound keeps demo input sane
# Prices sent as text must look like "12" or "12.50": ASCII digits only. Without this,
# Decimal() would also accept "1e2", "1_000" and non-ASCII digits such as "١٢".
# A leading minus is let through so "-1" gets the clearer "greater than 0" message.
PRICE_TEXT = re.compile(r"-?[0-9]{1,7}(\.[0-9]{1,2})?")
# Control characters (NUL, newline, tab...) and lone UTF-16 surrogates. SQLite's
# length() stops at a NUL, and a lone surrogate cannot be encoded as UTF-8, so both
# used to fail inside the database (HTTP 500) instead of being rejected (HTTP 400).
FORBIDDEN_CATEGORIES = {"Cc", "Cs"}


def has_forbidden_chars(text: str) -> bool:
    return any(unicodedata.category(ch) in FORBIDDEN_CATEGORIES for ch in text)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str, seed: bool) -> None:
    """Create the schema and seed sample rows once.

    Safe to call from several gunicorn workers at the same time: the
    BEGIN IMMEDIATE lock makes the check-then-insert atomic.
    """
    directory = os.path.dirname(db_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(SCHEMA)
        if seed:
            (count,) = conn.execute("SELECT COUNT(*) FROM products").fetchone()
            if count == 0:
                conn.executemany("INSERT INTO products (name, price_cents) VALUES (?, ?)", SEED_PRODUCTS)
                LOG.info("seeded %d sample products", len(SEED_PRODUCTS))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def row_to_product(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "price": float(Decimal(row["price_cents"]) / 100),
        "created_at": row["created_at"],
    }


def validate_product(payload: object) -> tuple[dict | None, list[str]]:
    """Return (clean_values, errors) for a create-product request body."""
    if not isinstance(payload, dict):
        return None, ["request body must be a JSON object"]

    errors: list[str] = []
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name is required and must be a non-empty string")
    elif len(name.strip()) > MAX_NAME_LENGTH:
        errors.append(f"name must be at most {MAX_NAME_LENGTH} characters")
    elif has_forbidden_chars(name.strip()):
        errors.append("name must not contain control characters")

    price = payload.get("price")
    price_cents = None
    if isinstance(price, bool) or not isinstance(price, (int, float, str)):
        errors.append("price is required and must be a number")
    elif isinstance(price, str) and not PRICE_TEXT.fullmatch(price.strip()):
        errors.append("price must be a number such as 12 or 12.50 (digits and at most 2 decimals)")
    else:
        try:
            amount = Decimal(price.strip() if isinstance(price, str) else str(price))
            if not amount.is_finite():
                raise InvalidOperation
        except InvalidOperation:
            errors.append("price must be a number")
        else:
            if amount <= 0 or amount > MAX_PRICE:
                errors.append(f"price must be greater than 0 and at most {MAX_PRICE}")
            elif amount != amount.quantize(Decimal("0.01")):
                errors.append("price can have at most 2 decimal places")
            else:
                price_cents = int(amount * 100)

    if errors:
        return None, errors
    return {"name": name.strip(), "price_cents": price_cents}, []


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        DB_PATH=os.getenv("DB_PATH", "/data/catalog.db"),
        SEED_DATA=_env_bool("SEED_DATA", True),
        MAX_CONTENT_LENGTH=16 * 1024,
        POD_NAME=os.getenv("POD_NAME") or os.getenv("HOSTNAME", "local"),
    )
    if config:
        app.config.update(config)

    init_db(app.config["DB_PATH"], seed=app.config["SEED_DATA"])

    def get_db() -> sqlite3.Connection:
        if "db" not in g:
            g.db = connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc: BaseException | None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok")

    @app.get("/readyz")
    def readyz():
        try:
            get_db().execute("SELECT 1 FROM products LIMIT 1")
        except sqlite3.Error as exc:
            LOG.warning("readiness check failed: %s", exc)
            return jsonify(status="unavailable"), 503
        return jsonify(status="ready")

    @app.get("/products")
    def list_products():
        # Parsed by hand: request.args.get(type=int) silently falls back to the
        # default for input such as "abc", which hid client errors.
        raw_limit = request.args.get("limit", "50")
        if not (
            raw_limit.isascii() and raw_limit.isdigit() and len(raw_limit) <= 3 and 1 <= int(raw_limit) <= 200
        ):
            return jsonify(error="limit must be an integer between 1 and 200"), 400
        limit = int(raw_limit)
        rows = (
            get_db()
            .execute(
                "SELECT id, name, price_cents, created_at FROM products ORDER BY id LIMIT ?",
                (limit,),
            )
            .fetchall()
        )
        products = [row_to_product(r) for r in rows]
        return jsonify(products=products, count=len(products), served_by=app.config["POD_NAME"])

    @app.get("/products/<int:product_id>")
    def get_product(product_id: int):
        row = (
            get_db()
            .execute("SELECT id, name, price_cents, created_at FROM products WHERE id = ?", (product_id,))
            .fetchone()
        )
        if row is None:
            return jsonify(error=f"product {product_id} not found"), 404
        return jsonify(row_to_product(row))

    @app.post("/products")
    def create_product():
        if not request.is_json:
            return jsonify(error="Content-Type must be application/json"), 415
        payload = request.get_json(silent=True)
        values, errors = validate_product(payload)
        if errors:
            return jsonify(error="validation failed", details=errors), 400
        db = get_db()
        cursor = db.execute(
            "INSERT INTO products (name, price_cents) VALUES (?, ?)",
            (values["name"], values["price_cents"]),
        )
        row = db.execute(
            "SELECT id, name, price_cents, created_at FROM products WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        LOG.info("created product id=%s", row["id"])
        response = jsonify(row_to_product(row))
        response.status_code = 201
        response.headers["Location"] = f"/products/{row['id']}"
        return response

    @app.get("/query")
    def legacy_query():
        """Kept for compatibility with the original recipe's /query endpoint."""
        rows = get_db().execute("SELECT id, name, price_cents FROM products ORDER BY id LIMIT 200").fetchall()
        return jsonify(
            records=[
                {"id": r["id"], "name": r["name"], "price": float(Decimal(r["price_cents"]) / 100)}
                for r in rows
            ]
        )

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException):
        return jsonify(error=exc.description or exc.name), exc.code

    @app.errorhandler(sqlite3.Error)
    def db_error(exc: sqlite3.Error):
        LOG.exception("database error: %s", exc)
        return jsonify(error="database error"), 500

    return app
