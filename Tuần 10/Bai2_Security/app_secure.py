import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Optional

import jwt
from flask import Flask, g, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from werkzeug.security import check_password_hash, generate_password_hash


# ---------------------------------------------------------------------------
# Input Validation Schemas (Pydantic v2 — reject extra fields / mass-assign)
# ---------------------------------------------------------------------------
class LoginPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("invalid email format")
        return v


class ItemCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    quantity: int = Field(default=1, ge=1, le=1000)
    price: float = Field(default=0.0, ge=0.0, le=1_000_000_000.0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class ItemUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    quantity: Optional[int] = Field(default=None, ge=1, le=1000)
    price: Optional[float] = Field(default=None, ge=0.0, le=1_000_000_000.0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


def _format_validation_errors(exc: ValidationError) -> list[dict]:
    return [
        {
            "field": ".".join(str(part) for part in err.get("loc", ())),
            "message": err.get("msg", "invalid value"),
        }
        for err in exc.errors(include_context=False)
    ]


# ---------------------------------------------------------------------------
# Database Helpers (Parameterized SQLite — prevents SQL Injection)
# ---------------------------------------------------------------------------
def _connect_db(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str) -> None:
    with closing(_connect_db(db_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                roles TEXT NOT NULL DEFAULT 'user'
            );

            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                price REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (owner_id) REFERENCES users (id)
            );
            """
        )

        # Seed demo accounts (passwords hashed with scrypt, never plaintext)
        seed_users = [
            ("alice@example.edu", "AlicePass#2026", "user"),
            ("bob@example.edu", "BobPass#2026", "user"),
            ("admin@example.edu", "AdminPass#2026", "admin,user"),
        ]
        for email, raw_pwd, roles in seed_users:
            exists = conn.execute(
                "SELECT id FROM users WHERE email = ?", (email,)
            ).fetchone()
            if not exists:
                conn.execute(
                    "INSERT INTO users (email, password_hash, roles) VALUES (?, ?, ?)",
                    (email, generate_password_hash(raw_pwd, method="scrypt"), roles),
                )
        conn.commit()


# ---------------------------------------------------------------------------
# Application Factory with 4 Production Security Layers
# ---------------------------------------------------------------------------
def create_app(
    jwt_secret: Optional[str] = None,
    db_path: Optional[str] = None,
    storage_uri: Optional[str] = None,
    force_https: Optional[bool] = None,
) -> Flask:
    # (1) LAYER 1: Secrets from environment (fail-closed if JWT_SECRET missing)
    resolved_secret = jwt_secret if jwt_secret is not None else os.environ["JWT_SECRET"]
    if len(resolved_secret) < 16:
        raise ValueError("JWT_SECRET must be at least 16 characters long")

    resolved_db = db_path or os.environ.get("DATABASE_PATH", "data.db")
    resolved_storage = storage_uri or os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    resolved_https = (
        force_https
        if force_https is not None
        else os.environ.get("FORCE_HTTPS", "true").lower() == "true"
    )

    app = Flask(__name__)
    app.config["DEBUG"] = False
    app.config["JWT_SECRET"] = resolved_secret
    app.config["DATABASE_PATH"] = resolved_db
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # 64 KB max body size

    init_db(resolved_db)

    # (2) LAYER 2: HTTPS & Security Headers via Flask-Talisman
    Talisman(
        app,
        force_https=resolved_https,
        strict_transport_security=True,
        strict_transport_security_max_age=31536000,
        strict_transport_security_include_subdomains=True,
        content_security_policy={"default-src": "'none'"},
        frame_options="DENY",
    )

    @app.after_request
    def harden_response_headers(resp):
        # Prevent caching of sensitive/authenticated responses
        if request.path.startswith("/api/"):
            resp.cache_control.no_store = True
            resp.cache_control.private = True
        resp.headers.pop("Server", None)
        return resp

    # (3) LAYER 3: Rate Limiting via Flask-Limiter (verified JWT sub or IP)
    def client_key() -> str:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            try:
                claims = jwt.decode(
                    token,
                    app.config["JWT_SECRET"],
                    algorithms=["HS256"],
                    options={"require": ["sub", "exp"]},
                )
                return f"u:{claims['sub']}"
            except (jwt.PyJWTError, KeyError):
                pass
        return f"ip:{get_remote_address()}"

    limiter = Limiter(
        key_func=client_key,
        app=app,
        storage_uri=resolved_storage,
        default_limits=["200/hour", "60/minute"],
        headers_enabled=True,
    )

    @app.errorhandler(429)
    def handle_rate_limit(e):
        return jsonify(error="too many requests", detail=str(e.description)), 429

    @app.errorhandler(413)
    def handle_payload_too_large(_e):
        return jsonify(error="payload too large"), 413

    # (4) LAYER 4: JWT Verification Decorator (allowlist HS256, require sub + exp)
    def jwt_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            auth_header = request.headers.get("Authorization", "")
            if not auth_header.startswith("Bearer "):
                return jsonify(error="missing token"), 401
            token = auth_header[7:].strip()
            try:
                claims = jwt.decode(
                    token,
                    app.config["JWT_SECRET"],
                    algorithms=["HS256"],
                    options={"require": ["sub", "exp"]},
                )
            except jwt.ExpiredSignatureError:
                return jsonify(error="token expired"), 401
            except jwt.PyJWTError:
                return jsonify(error="invalid token"), 401
            g.user = claims
            return fn(*args, **kwargs)

        return wrapper

    def _issue_token(user_row: sqlite3.Row, ttl_seconds: int = 900) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": str(user_row["id"]),
            "email": user_row["email"],
            "roles": [r for r in user_row["roles"].split(",") if r],
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
        }
        return jwt.encode(payload, app.config["JWT_SECRET"], algorithm="HS256")

    def _serialize_item(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "owner_id": row["owner_id"],
            "name": row["name"],
            "quantity": row["quantity"],
            "price": row["price"],
            "created_at": row["created_at"],
        }

    # ---------------- Public Health Check ----------------
    @app.get("/healthz")
    @limiter.exempt
    def healthz():
        return jsonify(status="ok"), 200

    # ---------------- Auth Endpoints ----------------
    @app.post("/api/auth/login")
    @limiter.limit("5/minute;20/hour", key_func=get_remote_address)
    def login():
        raw = request.get_json(silent=True)
        if not isinstance(raw, dict):
            return jsonify(error="invalid json payload"), 400
        try:
            data = LoginPayload.model_validate(raw)
        except ValidationError as exc:
            return jsonify(error="validation failed", details=_format_validation_errors(exc)), 400

        with closing(_connect_db(app.config["DATABASE_PATH"])) as conn:
            user = conn.execute(
                "SELECT id, email, password_hash, roles FROM users WHERE email = ?",
                (data.email,),
            ).fetchone()

        if not user or not check_password_hash(user["password_hash"], data.password):
            # Generic error prevents account enumeration
            return jsonify(error="invalid credentials"), 401

        return jsonify(
            access_token=_issue_token(user, ttl_seconds=900),
            token_type="Bearer",
            expires_in=900,
        ), 200

    @app.get("/api/me")
    @jwt_required
    def me():
        # Never return password_hash (OWASP API3)
        return jsonify(
            id=g.user["sub"],
            email=g.user["email"],
            roles=g.user.get("roles", []),
        ), 200

    # ---------------- CRUD Endpoints for /api/items ----------------
    @app.get("/api/items")
    @jwt_required
    def list_items():
        is_admin = "admin" in g.user.get("roles", [])
        with closing(_connect_db(app.config["DATABASE_PATH"])) as conn:
            if is_admin:
                rows = conn.execute(
                    "SELECT id, owner_id, name, quantity, price, created_at FROM items ORDER BY id"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, owner_id, name, quantity, price, created_at "
                    "FROM items WHERE owner_id = ? ORDER BY id",
                    (int(g.user["sub"]),),
                ).fetchall()
        return jsonify(items=[_serialize_item(r) for r in rows]), 200

    # Decorator order follows Slide 14: @limiter.limit -> @jwt_required -> handler
    @app.post("/api/items")
    @limiter.limit("10/minute")
    @jwt_required
    def create_item():
        raw = request.get_json(silent=True)
        if not isinstance(raw, dict):
            return jsonify(error="invalid json payload"), 400
        try:
            data = ItemCreatePayload.model_validate(raw)
        except ValidationError as exc:
            return jsonify(error="validation failed", details=_format_validation_errors(exc)), 400

        created_at = datetime.now(timezone.utc).isoformat()
        with closing(_connect_db(app.config["DATABASE_PATH"])) as conn:
            cur = conn.execute(
                "INSERT INTO items (owner_id, name, quantity, price, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (int(g.user["sub"]), data.name, data.quantity, data.price, created_at),
            )
            conn.commit()
            row = conn.execute(
                "SELECT id, owner_id, name, quantity, price, created_at FROM items WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()

        return jsonify(_serialize_item(row)), 201

    @app.get("/api/items/<int:item_id>")
    @jwt_required
    def get_item(item_id: int):
        with closing(_connect_db(app.config["DATABASE_PATH"])) as conn:
            row = conn.execute(
                "SELECT id, owner_id, name, quantity, price, created_at FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()
        if not row:
            return jsonify(error="not found"), 404
        # Ownership check prevents OWASP API1 (BOLA)
        if str(row["owner_id"]) != g.user["sub"] and "admin" not in g.user.get("roles", []):
            return jsonify(error="forbidden"), 403
        return jsonify(_serialize_item(row)), 200

    @app.put("/api/items/<int:item_id>")
    @jwt_required
    def update_item(item_id: int):
        raw = request.get_json(silent=True)
        if not isinstance(raw, dict):
            return jsonify(error="invalid json payload"), 400
        try:
            data = ItemUpdatePayload.model_validate(raw)
        except ValidationError as exc:
            return jsonify(error="validation failed", details=_format_validation_errors(exc)), 400

        with closing(_connect_db(app.config["DATABASE_PATH"])) as conn:
            row = conn.execute(
                "SELECT id, owner_id, name, quantity, price, created_at FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()
            if not row:
                return jsonify(error="not found"), 404
            if str(row["owner_id"]) != g.user["sub"] and "admin" not in g.user.get("roles", []):
                return jsonify(error="forbidden"), 403

            new_name = data.name if data.name is not None else row["name"]
            new_qty = data.quantity if data.quantity is not None else row["quantity"]
            new_price = data.price if data.price is not None else row["price"]

            conn.execute(
                "UPDATE items SET name = ?, quantity = ?, price = ? WHERE id = ?",
                (new_name, new_qty, new_price, item_id),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT id, owner_id, name, quantity, price, created_at FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()

        return jsonify(_serialize_item(updated)), 200

    @app.delete("/api/items/<int:item_id>")
    @jwt_required
    def delete_item(item_id: int):
        with closing(_connect_db(app.config["DATABASE_PATH"])) as conn:
            row = conn.execute(
                "SELECT id, owner_id FROM items WHERE id = ?", (item_id,)
            ).fetchone()
            if not row:
                return jsonify(error="not found"), 404
            if str(row["owner_id"]) != g.user["sub"] and "admin" not in g.user.get("roles", []):
                return jsonify(error="forbidden"), 403
            conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
            conn.commit()
        return "", 204

    return app


if __name__ == "__main__":
    application = create_app()
    port = int(os.environ.get("PORT", "5002"))
    use_https = os.environ.get("FORCE_HTTPS", "true").lower() == "true"
    application.run(
        host="127.0.0.1",
        port=port,
        ssl_context="adhoc" if use_https else None,
        debug=False,
    )
