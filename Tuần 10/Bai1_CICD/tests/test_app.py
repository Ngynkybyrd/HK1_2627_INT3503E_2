import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_healthz_returns_200(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert "version" in data
    assert "timestamp" in data


def test_readyz_returns_200(client):
    resp = client.get("/readyz")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ready"


def test_list_items_returns_seed_data(client):
    resp = client.get("/items")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["count"] == 2
    assert len(data["items"]) == 2


def test_create_item_success(client):
    resp = client.post("/items", json={"name": "Continuous Delivery", "price": 250000})
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["id"] == 3
    assert data["name"] == "Continuous Delivery"
    assert data["price"] == 250000


def test_create_item_rejects_invalid_input(client):
    resp = client.post("/items", json={"name": "", "price": -5})
    assert resp.status_code == 400
    assert "error" in resp.get_json()
