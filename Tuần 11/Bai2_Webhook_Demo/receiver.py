"""Merchant Webhook Receiver — xác thực HMAC-SHA256 + timestamp và chống xử lý trùng nguyên tử theo event_id."""

import hashlib
import hmac
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from typing import Optional

from flask import Flask, jsonify, request

SIGNATURE_TOLERANCE_SECONDS = 300


def compute_signature(secret: str, timestamp: int, raw_body: bytes) -> str:
    signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
    return hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()


def verify_signature(secret: str, header_value: str, raw_body: bytes, now: Optional[int] = None) -> tuple[bool, str]:
    if not header_value:
        return False, "missing X-Webhook-Signature header"

    parts: dict[str, str] = {}
    for segment in header_value.split(","):
        if "=" in segment:
            k, v = segment.strip().split("=", 1)
            parts[k.strip()] = v.strip()

    if "t" not in parts or "v1" not in parts:
        return False, "malformed signature header"

    try:
        ts = int(parts["t"])
    except ValueError:
        return False, "invalid timestamp"

    current = int(time.time()) if now is None else now
    if abs(current - ts) > SIGNATURE_TOLERANCE_SECONDS:
        return False, "timestamp outside replay tolerance window"

    expected = compute_signature(secret, ts, raw_body)
    if not hmac.compare_digest(expected, parts["v1"]):
        return False, "signature mismatch"

    return True, "ok"


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str) -> None:
    with closing(_connect(db_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS processed_events (
                event_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                processed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS revenue_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT UNIQUE NOT NULL,
                payment_id TEXT NOT NULL,
                order_id TEXT NOT NULL,
                amount INTEGER NOT NULL,
                currency TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            );
            """
        )
        conn.commit()


def create_receiver_app(
    webhook_secret: Optional[str] = None,
    db_path: Optional[str] = None,
    fail_first_n: int = 0,
) -> Flask:
    secret = webhook_secret or os.environ.get("WEBHOOK_SECRET", "whsec_demo_week11_secret_key")
    resolved_db = db_path or os.environ.get("RECEIVER_DB_PATH", "merchant_webhook.db")

    app = Flask(__name__)
    app.config["WEBHOOK_SECRET"] = secret
    app.config["DB_PATH"] = resolved_db
    # Bộ đếm mô phỏng lỗi 500 ở N lần nhận đầu tiên (kịch bản Slide 34)
    failure_state = {"remaining_500": fail_first_n, "total_deliveries": 0}

    init_db(resolved_db)

    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok"), 200

    @app.post("/merchant/simulate-failure")
    def set_failure_mode():
        body = request.get_json(silent=True) or {}
        failure_state["remaining_500"] = max(0, int(body.get("fail_first_n", 1)))
        return jsonify(remaining_500=failure_state["remaining_500"]), 200

    @app.get("/merchant/summary")
    def summary():
        with closing(_connect(app.config["DB_PATH"])) as conn:
            ledger_rows = conn.execute(
                "SELECT event_id, payment_id, order_id, amount, currency, recorded_at "
                "FROM revenue_ledger ORDER BY id"
            ).fetchall()
            total_revenue = sum(r["amount"] for r in ledger_rows)
            processed_count = conn.execute("SELECT COUNT(*) AS c FROM processed_events").fetchone()["c"]
        return jsonify(
            total_deliveries_received=failure_state["total_deliveries"],
            unique_events_processed=processed_count,
            total_revenue=total_revenue,
            ledger=[dict(r) for r in ledger_rows],
        ), 200

    @app.post("/webhooks/payment")
    def receive_payment_webhook():
        failure_state["total_deliveries"] += 1
        raw_body = request.get_data()

        # 1. Xác thực chữ ký HMAC-SHA256 & cửa sổ timestamp chống replay
        sig_header = request.headers.get("X-Webhook-Signature", "")
        ok, reason = verify_signature(app.config["WEBHOOK_SECRET"], sig_header, raw_body)
        if not ok:
            return jsonify(error="unauthorized", detail=reason), 401

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return jsonify(error="invalid json"), 400

        event_id = payload.get("event_id")
        event_type = payload.get("event_type")
        data = payload.get("data")
        if not isinstance(event_id, str) or not event_id or not isinstance(data, dict):
            return jsonify(error="missing event_id or data"), 400

        # 2. Mô phỏng sự cố tạm thời 500 ở lần gửi đầu (trước khi ghi DB)
        if failure_state["remaining_500"] > 0:
            failure_state["remaining_500"] -= 1
            return jsonify(
                error="temporary merchant outage (simulated 500)",
                event_id=event_id,
                attempt=request.headers.get("X-Webhook-Attempt", "1"),
            ), 500

        # 3. Xử lý nguyên tử (atomic transaction): chèn event_id + cộng doanh thu
        now_iso = datetime.now(timezone.utc).isoformat()
        with closing(_connect(app.config["DB_PATH"])) as conn:
            try:
                conn.execute(
                    "INSERT INTO processed_events (event_id, event_type, processed_at) VALUES (?, ?, ?)",
                    (event_id, str(event_type), now_iso),
                )
                if event_type == "payment.paid":
                    conn.execute(
                        "INSERT INTO revenue_ledger (event_id, payment_id, order_id, amount, currency, recorded_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            event_id,
                            str(data.get("payment_id", "")),
                            str(data.get("order_id", "")),
                            int(data.get("amount", 0)),
                            str(data.get("currency", "VND")),
                            now_iso,
                        ),
                    )
                conn.commit()
            except sqlite3.IntegrityError:
                conn.rollback()
                return jsonify(
                    status="duplicate_ignored",
                    duplicate=True,
                    event_id=event_id,
                    message="Event already processed; business logic skipped.",
                ), 200

        return jsonify(
            status="processed",
            duplicate=False,
            event_id=event_id,
            event_type=event_type,
        ), 200

    return app


if __name__ == "__main__":
    fail_n = int(os.environ.get("FAIL_FIRST_N", "1"))
    port = int(os.environ.get("PORT", "5011"))
    app = create_receiver_app(fail_first_n=fail_n)
    app.run(host="127.0.0.1", port=port, debug=False)
