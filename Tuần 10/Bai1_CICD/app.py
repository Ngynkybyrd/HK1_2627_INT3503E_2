import os
from datetime import datetime, timezone
from flask import Flask, jsonify, request


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["APP_VERSION"] = os.environ.get("APP_VERSION", "dev")

    items = [
        {"id": 1, "name": "SOA Handbook", "price": 120000},
        {"id": 2, "name": "Designing APIs", "price": 180000},
    ]

    @app.get("/healthz")
    def healthz():
        """Liveness probe — xác nhận process còn sống, không kiểm tra DB."""
        return jsonify(
            status="ok",
            version=app.config["APP_VERSION"],
            timestamp=datetime.now(timezone.utc).isoformat(),
        ), 200

    @app.get("/readyz")
    def readyz():
        """Readiness probe — xác nhận service sẵn sàng nhận traffic."""
        return jsonify(status="ready", version=app.config["APP_VERSION"]), 200

    @app.get("/items")
    def list_items():
        return jsonify(items=items, count=len(items)), 200

    @app.post("/items")
    def create_item():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="invalid json payload"), 400

        name = body.get("name")
        price = body.get("price", 0)
        if not isinstance(name, str) or not (1 <= len(name.strip()) <= 64):
            return jsonify(error="name must be a non-empty string (1..64 chars)"), 400
        if not isinstance(price, (int, float)) or isinstance(price, bool) or price < 0:
            return jsonify(error="price must be a non-negative number"), 400

        new_item = {
            "id": (items[-1]["id"] + 1) if items else 1,
            "name": name.strip(),
            "price": price,
        }
        items.append(new_item)
        return jsonify(new_item), 201

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
