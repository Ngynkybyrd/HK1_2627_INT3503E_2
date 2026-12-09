# Hands-on & Demo Webhook Hệ thống Thanh toán (Slide 33–34)

## Thành phần
- [DESIGN.md](DESIGN.md): trả lời đầy đủ 3 phần `a`, `b`, `c` của bài Hands-on Slide 33 (payload JSON `payment.paid`, chiến lược retry + deduplication, header xác thực `X-Webhook-Signature` HMAC-SHA256 + timestamp).
- [receiver.py](receiver.py): Merchant Webhook endpoint (`POST /webhooks/payment`, `GET /merchant/summary`) xác thực chữ ký HMAC-SHA256 + cửa sổ chống replay `300s`, lưu `processed_events` và `revenue_ledger` trong cùng 1 SQLite transaction để chống cộng trùng doanh thu.
- [sender.py](sender.py): Payment Gateway dispatcher ký payload và retry bằng **Exponential Backoff + Jitter** (tôn trọng `Retry-After` cho `429`, **không** retry lỗi `400/401/403/404`).
- [run_demo.py](run_demo.py): chạy live kịch bản Slide 34, log kết quả lưu tại [demo_output.txt](demo_output.txt).
- [tests/test_webhook.py](tests/test_webhook.py): bộ kiểm thử `pytest` (`3/3 passed`).

## Kết quả chạy thực tế
1. **Lần 1** receiver mô phỏng sập trả `500` → sender backoff `0.345s` → **Lần 2** retry với cùng `event_id` → receiver trả `200`, cộng doanh thu `+500,000 VND`.
2. **Gửi trùng cùng `event_id`** → receiver phát hiện trùng qua `PRIMARY KEY (event_id)`, trả `200` (`duplicate_ignored`), doanh thu **giữ nguyên `500,000 VND`**.
3. **Sai chữ ký HMAC / quá hạn replay** → receiver trả `401 Unauthorized` và sender dừng ngay (không retry `401`).

## Cách chạy
```powershell
python -m pip install -r requirements.txt
pytest -v tests
python run_demo.py
```
