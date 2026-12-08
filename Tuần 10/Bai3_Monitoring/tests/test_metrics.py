import sys
from pathlib import Path

import pytest
from prometheus_client import CollectorRegistry

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


@pytest.fixture
def client():
    app = create_app(registry=CollectorRegistry())
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_metrics_endpoint_exposes_red_series(client):
    assert client.get("/api/orders").status_code == 200
    assert client.post("/api/orders", json={"item": "Monitoring Book"}).status_code == 201
    assert client.get("/api/fail").status_code == 500

    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Verify RED metric families exported by prometheus_flask_exporter
    assert "flask_http_request_total" in body
    assert "flask_http_request_duration_seconds_bucket" in body
    assert 'status="200"' in body
    assert 'status="201"' in body
    assert 'status="500"' in body


def test_request_id_header_attached(client):
    resp = client.get("/api/orders/1")
    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID")
