import json
import sys
import threading
import time
from pathlib import Path

import pytest
import requests
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from receiver import compute_signature, create_receiver_app
from sender import build_payment_paid_event, send_webhook_with_retry

SECRET = "whsec_unit_test_secret_2026"


@pytest.fixture
def live_receiver(tmp_path):
    db_file = str(tmp_path / "merchant_test.db")
    app = create_receiver_app(webhook_secret=SECRET, db_path=db_file, fail_first_n=1)
    server = make_server("127.0.0.1", 0, app)
    port = server.server_port
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_retry_after_500_then_deduplicate_same_event_id(live_receiver):
    event = build_payment_paid_event(
        event_id="evt_retry_001",
        payment_id="pay_101",
        order_id="ord_101",
        amount=350000,
    )

    # Lần 1 nhận 500, lần 2 retry thành công 200
    res = send_webhook_with_retry(
        f"{live_receiver}/webhooks/payment",
        event,
        secret=SECRET,
        max_attempts=3,
        base_delay=0.05,
        sleep_fn=lambda _s: None,
    )
    assert res.delivered is True
    assert len(res.attempts) == 2
    assert res.attempts[0].status_code == 500
    assert res.attempts[1].status_code == 200
    assert json.loads(res.attempts[1].response_body)["duplicate"] is False

    # Gửi trùng cùng event_id -> trả 200 duplicate_ignored, không cộng tiền lần 2
    dup = send_webhook_with_retry(
        f"{live_receiver}/webhooks/payment",
        event,
        secret=SECRET,
        max_attempts=2,
        base_delay=0.05,
        sleep_fn=lambda _s: None,
    )
    assert dup.delivered is True
    assert len(dup.attempts) == 1
    assert json.loads(dup.attempts[0].response_body)["duplicate"] is True

    summary = requests.get(f"{live_receiver}/merchant/summary", timeout=3).json()
    assert summary["unique_events_processed"] == 1
    assert summary["total_revenue"] == 350000


def test_rejects_invalid_hmac_signature_without_retrying(live_receiver):
    event = build_payment_paid_event(
        event_id="evt_bad_sig",
        payment_id="pay_bad",
        order_id="ord_bad",
        amount=999000,
    )
    res = send_webhook_with_retry(
        f"{live_receiver}/webhooks/payment",
        event,
        secret=SECRET,
        max_attempts=4,
        base_delay=0.05,
        sleep_fn=lambda _s: None,
        override_signature=f"t={int(time.time())},v1=000000000000",
    )
    assert res.delivered is False
    # Không retry mù quáng lỗi 401
    assert len(res.attempts) == 1
    assert res.attempts[0].status_code == 401


def test_rejects_expired_replay_timestamp(live_receiver):
    event = build_payment_paid_event(
        event_id="evt_replay_old",
        payment_id="pay_old",
        order_id="ord_old",
        amount=100000,
    )
    raw = json.dumps(event, separators=(",", ":")).encode("utf-8")
    old_ts = int(time.time()) - 600  # Quá cửa sổ 300s
    old_sig = f"t={old_ts},v1={compute_signature(SECRET, old_ts, raw)}"

    resp = requests.post(
        f"{live_receiver}/webhooks/payment",
        data=raw,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": old_sig},
        timeout=3,
    )
    assert resp.status_code == 401
    assert "replay" in resp.json()["detail"]
