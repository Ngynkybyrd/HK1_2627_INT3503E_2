"""Payment Gateway Webhook Sender — ký HMAC-SHA256 và retry theo Exponential Backoff + Jitter."""

import json
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional

import requests

from receiver import compute_signature

RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


@dataclass
class DeliveryAttempt:
    attempt: int
    status_code: Optional[int]
    response_body: str
    backoff_seconds: float = 0.0
    error: Optional[str] = None


@dataclass
class DeliveryResult:
    event_id: str
    delivered: bool
    attempts: list[DeliveryAttempt] = field(default_factory=list)


def build_payment_paid_event(
    event_id: str,
    payment_id: str,
    order_id: str,
    amount: int,
    currency: str = "VND",
    merchant_id: str = "m_vn_42",
) -> dict:
    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "event_id": event_id,
        "event_type": "payment.paid",
        "api_version": "2026-12-01",
        "created_at": now_iso,
        "data": {
            "payment_id": payment_id,
            "order_id": order_id,
            "merchant_id": merchant_id,
            "amount": amount,
            "currency": currency,
            "status": "paid",
            "paid_at": now_iso,
        },
    }


def send_webhook_with_retry(
    url: str,
    event: dict,
    secret: str,
    max_attempts: int = 4,
    base_delay: float = 0.25,
    timeout: float = 3.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    override_signature: Optional[str] = None,
) -> DeliveryResult:
    raw_body = json.dumps(event, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    event_id = event["event_id"]
    result = DeliveryResult(event_id=event_id, delivered=False)

    for attempt in range(1, max_attempts + 1):
        ts = int(time.time())
        sig = override_signature or f"t={ts},v1={compute_signature(secret, ts, raw_body)}"
        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Id": event_id,
            "X-Webhook-Attempt": str(attempt),
            "X-Webhook-Signature": sig,
        }

        try:
            resp = requests.post(url, data=raw_body, headers=headers, timeout=timeout)
            status = resp.status_code
            body_text = resp.text.strip()
            err_msg = None
        except requests.RequestException as exc:
            status = None
            body_text = ""
            err_msg = str(exc)

        # 2xx -> giao thành công, dừng retry
        if status is not None and 200 <= status < 300:
            result.attempts.append(DeliveryAttempt(attempt=attempt, status_code=status, response_body=body_text))
            result.delivered = True
            return result

        # Không retry lỗi 4xx ngoài 408/429 (Slide 31: tránh retry mù quáng 400/401/403/404)
        should_retry = (status is None) or (status in RETRYABLE_STATUS_CODES)
        if not should_retry or attempt == max_attempts:
            result.attempts.append(
                DeliveryAttempt(attempt=attempt, status_code=status, response_body=body_text, error=err_msg)
            )
            return result

        # Tính Exponential Backoff + Jitter (tôn trọng Retry-After nếu server gửi)
        retry_after_val: Optional[float] = None
        if status == 429 and "resp" in locals():
            ra = resp.headers.get("Retry-After")
            if ra and ra.isdigit():
                retry_after_val = float(ra)

        backoff = retry_after_val if retry_after_val is not None else (
            base_delay * (2 ** (attempt - 1)) + random.uniform(0.0, base_delay * 0.5)
        )
        backoff = round(backoff, 3)
        result.attempts.append(
            DeliveryAttempt(
                attempt=attempt,
                status_code=status,
                response_body=body_text,
                backoff_seconds=backoff,
                error=err_msg,
            )
        )
        sleep_fn(backoff)

    return result
