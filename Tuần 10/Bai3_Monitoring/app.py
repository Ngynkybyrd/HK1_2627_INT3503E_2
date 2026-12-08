import json
import logging
import os
import random
import time
import uuid
from datetime import datetime, timezone

from flask import Flask, g, jsonify, request
from prometheus_client import CollectorRegistry, REGISTRY
from prometheus_flask_exporter import PrometheusMetrics


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status", "duration_ms"):
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = val
        return json.dumps(payload, ensure_ascii=False)


def _configure_logger() -> logging.Logger:
    logger = logging.getLogger("week10_monitoring_api")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


def create_app(registry: CollectorRegistry | None = None) -> Flask:
    app = Flask(__name__)
    logger = _configure_logger()

    # Expose /metrics with tuned latency histogram buckets (seconds) and low-cardinality endpoint grouping
    metrics = PrometheusMetrics(
        app,
        group_by="endpoint",
        buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
        registry=registry if registry is not None else REGISTRY,
    )
    metrics.info("flask_api_info", "Week 10 Monitoring Flask API", version=os.environ.get("APP_VERSION", "1.0.0"))

    orders = {
        1: {"id": 1, "item": "SOA Textbook", "amount": 150000, "status": "paid"},
        2: {"id": 2, "item": "Cloud Architecture", "amount": 220000, "status": "pending"},
    }
    next_id = {"value": 3}

    @app.before_request
    def start_request_timer():
        g.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        g.started_at = time.perf_counter()

    @app.after_request
    def log_request(response):
        duration_ms = round((time.perf_counter() - getattr(g, "started_at", time.perf_counter())) * 1000, 2)
        response.headers["X-Request-ID"] = getattr(g, "request_id", "")
        if request.path != "/metrics":
            logger.info(
                "http_request",
                extra={
                    "request_id": getattr(g, "request_id", ""),
                    "method": request.method,
                    "path": request.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
        return response

    @app.get("/health")
    @app.get("/healthz")
    @metrics.do_not_track()
    def health():
        return jsonify(status="ok"), 200

    @app.get("/api/orders")
    def list_orders():
        # Small realistic processing jitter (15ms - 60ms)
        time.sleep(random.uniform(0.015, 0.06))
        return jsonify(orders=list(orders.values()), count=len(orders)), 200

    @app.post("/api/orders")
    def create_order():
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get("item"), str) or not body["item"].strip():
            return jsonify(error="invalid order payload"), 400
        time.sleep(random.uniform(0.03, 0.12))
        oid = next_id["value"]
        next_id["value"] += 1
        order = {
            "id": oid,
            "item": body["item"].strip(),
            "amount": body.get("amount", 100000),
            "status": "created",
        }
        orders[oid] = order
        return jsonify(order), 201

    @app.get("/api/orders/<int:order_id>")
    def get_order(order_id: int):
        order = orders.get(order_id)
        if not order:
            return jsonify(error="order not found"), 404
        return jsonify(order), 200

    @app.get("/api/slow")
    def slow_endpoint():
        """Mô phỏng endpoint chậm để quan sát p95/p99 latency và kích hoạt alert ApiP95High."""
        delay = min(max(float(request.args.get("delay", "1.15")), 0.0), 3.0)
        time.sleep(delay)
        return jsonify(status="slow_ok", delay_seconds=delay), 200

    @app.get("/api/fail")
    def fail_endpoint():
        """Mô phỏng lỗi 500 để quan sát Error Rate trên dashboard RED."""
        return jsonify(error="simulated upstream failure"), 500

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), threaded=True)
