import sys
import time
from pathlib import Path

import jwt
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app_secure import create_app

TEST_SECRET = "super-secret-jwt-key-for-week10-tests-2026"


@pytest.fixture
def client(tmp_path):
    db_file = str(tmp_path / "test_secure.db")
    app = create_app(
        jwt_secret=TEST_SECRET,
        db_path=db_file,
        storage_uri="memory://",
        force_https=True,
    )
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def _login(client, email: str, password: str) -> str:
    resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        base_url="https://localhost",
    )
    assert resp.status_code == 200
    return resp.get_json()["access_token"]


def test_layer1_requires_jwt_secret_env(monkeypatch, tmp_path):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(KeyError):
        create_app(db_path=str(tmp_path / "missing.db"))


def test_layer2_talisman_security_headers_and_https_redirect(client):
    # Plain HTTP is redirected to HTTPS by Talisman
    http_resp = client.get("/healthz", base_url="http://localhost")
    assert http_resp.status_code == 302
    assert http_resp.headers["Location"].startswith("https://")

    # HTTPS response carries HSTS, CSP, nosniff, DENY, and Cache-Control: no-store
    token = _login(client, "alice@example.edu", "AlicePass#2026")
    resp = client.get(
        "/api/me",
        headers={"Authorization": f"Bearer {token}"},
        base_url="https://localhost",
    )
    assert resp.status_code == 200
    assert "max-age=31536000" in resp.headers.get("Strict-Transport-Security", "")
    assert "default-src 'none'" in resp.headers.get("Content-Security-Policy", "")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert "no-store" in resp.headers.get("Cache-Control", "")


def test_layer4_jwt_rejects_missing_invalid_and_expired_tokens(client):
    # Missing token -> 401
    r1 = client.post("/api/items", json={"name": "Book"}, base_url="https://localhost")
    assert r1.status_code == 401

    # Invalid signature -> 401
    fake = jwt.encode(
        {"sub": "1", "exp": int(time.time()) + 300}, "wrong-secret", algorithm="HS256"
    )
    r2 = client.post(
        "/api/items",
        json={"name": "Book"},
        headers={"Authorization": f"Bearer {fake}"},
        base_url="https://localhost",
    )
    assert r2.status_code == 401

    # Expired token -> 401
    expired = jwt.encode(
        {"sub": "1", "exp": int(time.time()) - 10}, TEST_SECRET, algorithm="HS256"
    )
    r3 = client.post(
        "/api/items",
        json={"name": "Book"},
        headers={"Authorization": f"Bearer {expired}"},
        base_url="https://localhost",
    )
    assert r3.status_code == 401


def test_layer4_input_validation_and_mass_assignment_blocked(client):
    token = _login(client, "alice@example.edu", "AlicePass#2026")
    headers = {"Authorization": f"Bearer {token}"}

    # Blank name -> 400
    r1 = client.post(
        "/api/items",
        json={"name": "   ", "quantity": 1, "price": 10},
        headers=headers,
        base_url="https://localhost",
    )
    assert r1.status_code == 400

    # Negative price -> 400
    r2 = client.post(
        "/api/items",
        json={"name": "Valid", "quantity": 1, "price": -5},
        headers=headers,
        base_url="https://localhost",
    )
    assert r2.status_code == 400

    # Extra / mass-assignment field (owner_id) -> 400
    r3 = client.post(
        "/api/items",
        json={"name": "Hijack", "owner_id": 999},
        headers=headers,
        base_url="https://localhost",
    )
    assert r3.status_code == 400


def test_crud_and_bola_ownership_protection(client):
    alice_token = _login(client, "alice@example.edu", "AlicePass#2026")
    bob_token = _login(client, "bob@example.edu", "BobPass#2026")
    alice_h = {"Authorization": f"Bearer {alice_token}"}
    bob_h = {"Authorization": f"Bearer {bob_token}"}

    # Create
    created = client.post(
        "/api/items",
        json={"name": "SOA Book", "quantity": 2, "price": 150000},
        headers=alice_h,
        base_url="https://localhost",
    )
    assert created.status_code == 201
    item_id = created.get_json()["id"]

    # Read own
    read_own = client.get(
        f"/api/items/{item_id}", headers=alice_h, base_url="https://localhost"
    )
    assert read_own.status_code == 200

    # BOLA: Bob cannot read or delete Alice's item -> 403
    bob_read = client.get(
        f"/api/items/{item_id}", headers=bob_h, base_url="https://localhost"
    )
    assert bob_read.status_code == 403

    bob_del = client.delete(
        f"/api/items/{item_id}", headers=bob_h, base_url="https://localhost"
    )
    assert bob_del.status_code == 403

    # Update & Delete own
    upd = client.put(
        f"/api/items/{item_id}",
        json={"name": "SOA Book v2", "price": 175000},
        headers=alice_h,
        base_url="https://localhost",
    )
    assert upd.status_code == 200
    assert upd.get_json()["name"] == "SOA Book v2"

    deleted = client.delete(
        f"/api/items/{item_id}", headers=alice_h, base_url="https://localhost"
    )
    assert deleted.status_code == 204


def test_layer3_rate_limit_triggers_429(client):
    token = _login(client, "alice@example.edu", "AlicePass#2026")
    headers = {"Authorization": f"Bearer {token}"}

    statuses = []
    last_resp = None
    for idx in range(11):
        resp = client.post(
            "/api/items",
            json={"name": f"Item {idx}", "quantity": 1, "price": 10},
            headers=headers,
            base_url="https://localhost",
        )
        statuses.append(resp.status_code)
        last_resp = resp

    assert statuses[:10] == [201] * 10
    assert statuses[10] == 429
    assert "X-RateLimit-Limit" in last_resp.headers
    assert "Retry-After" in last_resp.headers
