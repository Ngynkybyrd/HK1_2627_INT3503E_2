"""Chạy live demo kịch bản Slide 34: receiver trả 500 -> sender retry -> duplicate ignored -> sai chữ ký bị chặn."""

import json
import os
import tempfile
import threading
import time
from pathlib import Path

import requests
from werkzeug.serving import make_server

from receiver import create_receiver_app
from sender import build_payment_paid_event, send_webhook_with_retry


def run_demo() -> str:
    secret = "whsec_demo_week11_secret_key"
    lines: list[str] = []

    def log(msg: str = "") -> None:
        print(msg)
        lines.append(msg)

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "demo_merchant.db")
        # Cấu hình receiver cố tình trả 500 ở lần đầu (đúng kịch bản Slide 34)
        app = create_receiver_app(webhook_secret=secret, db_path=db_path, fail_first_n=1)
        server = make_server("127.0.0.1", 5011, app)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        time.sleep(0.3)

        try:
            webhook_url = "http://127.0.0.1:5011/webhooks/payment"
            summary_url = "http://127.0.0.1:5011/merchant/summary"

            event = build_payment_paid_event(
                event_id="evt_20261209_pay_001",
                payment_id="pay_98421",
                order_id="ord_2026_001",
                amount=500000,
                currency="VND",
            )

            log("==================================================================")
            log("DEMO WEBHOOK THANH TOAN (SLIDE 33-34)")
            log("==================================================================")
            log("\n[Payload payment.paid]")
            log(json.dumps(event, indent=2, ensure_ascii=False))

            log("\n[Kich ban 1] Lan dau receiver tra 500 -> Sender retry voi Exponential Backoff + Jitter")
            res1 = send_webhook_with_retry(webhook_url, event, secret=secret, max_attempts=4, base_delay=0.25)
            for a in res1.attempts:
                log(
                    f"  Attempt #{a.attempt}: HTTP {a.status_code} | backoff={a.backoff_seconds}s | body={a.response_body}"
                )
            log(f"  => Delivered: {res1.delivered}")

            log("\n[Kich ban 2] At-least-once: gui lai CUNG event_id lan nua (kiem tra chong cong trung doanh thu)")
            res2 = send_webhook_with_retry(webhook_url, event, secret=secret, max_attempts=2, base_delay=0.25)
            for a in res2.attempts:
                log(f"  Duplicate Attempt #{a.attempt}: HTTP {a.status_code} | body={a.response_body}")

            log("\n[Kich ban 3] Gui webhook sai chu ky HMAC (ky vong: 401 va Sender KHONG retry 401)")
            bad_event = build_payment_paid_event(
                event_id="evt_20261209_pay_tampered",
                payment_id="pay_99999",
                order_id="ord_fake",
                amount=9999999,
            )
            res3 = send_webhook_with_retry(
                webhook_url,
                bad_event,
                secret=secret,
                max_attempts=3,
                override_signature=f"t={int(time.time())},v1=deadbeef_invalid_signature",
            )
            log(f"  Total attempts (khong retry 401): {len(res3.attempts)}")
            for a in res3.attempts:
                log(f"  Attempt #{a.attempt}: HTTP {a.status_code} | body={a.response_body}")

            summary = requests.get(summary_url, timeout=3).json()
            log("\n[Tong ket so cai Merchant (GET /merchant/summary)]")
            log(json.dumps(summary, indent=2, ensure_ascii=False))
            assert summary["unique_events_processed"] == 1
            assert summary["total_revenue"] == 500000
            log("\nKET LUAN: Du nhan 3 luot goi (500 -> 200 -> duplicate 200) + 1 luot 401, doanh thu chi cong DUNG 1 LAN = 500,000 VND.")
        finally:
            server.shutdown()

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    output = run_demo()
    out_file = Path(__file__).resolve().parent / "demo_output.txt"
    out_file.write_text(output, encoding="utf-8")
