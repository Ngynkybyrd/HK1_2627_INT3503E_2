# Hands-on (Slide 33): Thiết kế Webhook cho Hệ thống Thanh toán

## a. Payload JSON chuẩn cho sự kiện `payment.paid`

Mỗi sự kiện nghiệp vụ được gắn một `event_id` **duy nhất theo sự kiện** (giữ nguyên qua mọi lần retry, **không** sinh ID mới ở mỗi lần gửi):

```json
{
  "event_id": "evt_01JFK8P3W2X9A7B4C5D6E7F8",
  "event_type": "payment.paid",
  "api_version": "2026-12-01",
  "created_at": "2026-12-09T10:00:00Z",
  "data": {
    "payment_id": "pay_98421",
    "order_id": "ord_2026_001",
    "merchant_id": "m_vn_42",
    "amount": 500000,
    "currency": "VND",
    "status": "paid",
    "paid_at": "2026-12-09T09:59:58Z"
  }
}
```

### Ý nghĩa các trường chính
- `event_id`: khóa chống trùng (idempotency / deduplication key) phía merchant receiver.
- `event_type`: loại sự kiện (`payment.paid`, `payment.failed`, `payment.refunded`) giúp định tuyến handler.
- `created_at` & `data.paid_at`: hỗ trợ xử lý sự kiện đến trễ / sai thứ tự (out-of-order delivery).
- `data`: chứa đầy đủ ngữ cảnh giao dịch (`payment_id`, `order_id`, `amount`, `currency`, `status`) để merchant đối soát mà không cần gọi ngược API ngay lập tức.

---

## b. Xử lý khi Merchant endpoint sập lần đầu & khi nhận trùng sự kiện

### Phía Payment Gateway (Sender)
1. **Phân loại lỗi để retry an toàn:**
   - **Retry:** lỗi mạng/timeout, `408`, `429 Too Many Requests` (tôn trọng header `Retry-After`), `5xx` (`500/502/503/504`).
   - **Không retry mù quáng:** `400`, `401`, `403`, `404` (lỗi cấu hình/xác thực cần khắc phục trước).
2. **Chiến lược Exponential Backoff + Jitter có giới hạn:**
   - Khoảng chờ tăng dần theo hàm mũ (`base * 2^(attempt-1)` + jitter ngẫu nhiên) để tránh "thundering herd" khi endpoint merchant vừa hồi phục.
   - Giữ **nguyên `event_id`** và raw payload ở mọi lần gửi lại; đính kèm `X-Webhook-Attempt: <n>` để theo dõi log.
   - Giới hạn số lần thử (`max_attempts`) và tổng thời gian; nếu vẫn thất bại thì đẩy vào **Dead Letter Queue (DLQ)** và cảnh báo cho merchant.

### Phía Merchant (Receiver)
- Cơ chế giao hàng của webhook có retry là **at-least-once**, nên merchant **bắt buộc phải idempotent**:
  - Lưu bảng `processed_events(event_id PRIMARY KEY, received_at)` **trong cùng một DB transaction** với thao tác ghi sổ doanh thu (`ledger`).
  - Khi nhận sự kiện:
    1. Thử `INSERT INTO processed_events(event_id, ...)` trong transaction.
    2. Nếu **chưa tồn tại**: ghi sổ doanh thu (`+amount`), commit transaction và trả `200 OK`.
    3. Nếu **đã tồn tại** (`IntegrityError` / unique conflict): **bỏ qua không cộng tiền lại**, trả `200 OK` (`{"status": "duplicate_ignored"}`) để sender dừng retry.
  - Nếu lỗi xảy ra giữa chừng trước khi commit (ví dụ trả `500`), transaction rollback → cả `processed_events` lẫn `ledger` đều không đổi → lần retry tiếp theo vẫn xử lý đúng 1 lần.

---

## c. Header xác thực & Cơ chế chống trùng / chống Replay

### Header xác thực đề xuất
```http
X-Webhook-Id: evt_01JFK8P3W2X9A7B4C5D6E7F8
X-Webhook-Attempt: 2
X-Webhook-Signature: t=1765274400,v1=<hex(HMAC-SHA256(webhook_secret, "1765274400." + raw_body))>
```

### Quy trình xác minh phía Receiver
1. **Kiểm tra chữ ký HMAC-SHA256** trên `raw_body` kết hợp timestamp `t`, dùng `hmac.compare_digest` (constant-time comparison) để chống timing attack; sai hoặc thiếu chữ ký → trả `401 Unauthorized`.
2. **Kiểm tra cửa sổ thời gian (Replay Protection):** từ chối nếu `|now - t| > 300` giây (5 phút).
3. **Deduplication theo `event_id`:** kiểm tra/chèn `event_id` với `PRIMARY KEY` trong cùng transaction nghiệp vụ để đảm bảo mỗi giao dịch chỉ được cộng doanh thu **đúng 1 lần**.
