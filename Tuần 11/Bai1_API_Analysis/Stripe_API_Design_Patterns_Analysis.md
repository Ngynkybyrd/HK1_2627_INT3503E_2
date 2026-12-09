# Bài tập về nhà Tuần 11–12: Phân tích API Design Patterns & Anti-Patterns của **Stripe API**

- **API được chọn:** [Stripe REST API (`v1`)](https://docs.stripe.com/api) — nền tảng hạ tầng thanh toán trực tuyến phổ biến, thường được dùng làm chuẩn tham chiếu trong thiết kế Web API production.
- **Khung phân tích:** Đối chiếu trực tiếp 5 họ mẫu thiết kế trong giáo trình JJ Geewax (*API Design Patterns*) và slide [SOA - B11-12 - API-Design-Patterns.pdf](../SOA%20-%20B11-12%20-%20API-Design-Patterns.pdf).

---

## 1. Tổng quan ánh xạ 5 họ API Design Patterns trong Stripe API

| Họ pattern | Mẫu cụ thể Stripe áp dụng | Endpoint / Cơ chế minh họa |
| :--- | :--- | :--- |
| **1. CRUD lõi** | Standard Methods, Custom Methods | `GET /v1/customers/{id}`, `POST /v1/customers`, `DELETE /v1/customers/{id}`, `POST /v1/payment_intents/{id}/confirm` |
| **2. Truy vấn & Batch** | Cursor Pagination, Filtering | `GET /v1/charges?customer=cus_123&limit=20&starting_after=ch_abc` |
| **3. Quan hệ** | Cross Reference, Selective Embedding (`expand[]`), Nested Resource, Association Resource | `customer: "cus_123"`, `?expand[]=customer`, `/v1/customers/{id}/balance_transactions`, `SubscriptionItem` |
| **4. Bất đồng bộ** | Long-Running Operation, Rerunnable / Scheduled Job, Webhook Push | `POST /v1/reporting/report_runs` → `GET /v1/reporting/report_runs/{id}`, `SubscriptionSchedule`, `payment_intent.succeeded` |
| **5. Bền vững (Resilience)** | Request Deduplication (`Idempotency-Key`), Exponential Backoff + Jitter + `Retry-After` | `Idempotency-Key: pay_8f2a...`, `429` + `Retry-After`, `Stripe-Should-Retry` |

---

## 2. Phân tích chi tiết từng họ Pattern

### 2.1. Họ 1 — CRUD lõi (Standard Methods & Custom Methods)
- **Standard Methods (Slide 6–8):**
  - Stripe đặt tên tài nguyên dạng danh từ số nhiều nhất quán (`/v1/customers`, `/v1/payment_intents`, `/v1/invoices`, `/v1/refunds`), dùng `GET` để đọc/liệt kê (safe & idempotent), `POST` để tạo mới, `DELETE` để xóa.
  - Mọi ID đều có **prefix nhận diện loại tài nguyên** (`cus_...`, `pi_...`, `ch_...`, `evt_...`), giúp giảm lỗi truyền nhầm ID giữa các endpoint và hỗ trợ debug nhanh.
- **Custom Methods (Slide 11):**
  - Các hành vi nghiệp vụ thanh toán không phải đọc–ghi thuần túy được tách thành custom action rõ ngữ nghĩa gắn với tài nguyên:
    - `POST /v1/payment_intents/{id}/confirm` (xác nhận thanh toán)
    - `POST /v1/payment_intents/{id}/capture` (thu tiền sau khi giữ hạn mức)
    - `POST /v1/payment_intents/{id}/cancel` (hủy giao dịch)
    - `POST /v1/invoices/{id}/finalize` (chốt hóa đơn)

### 2.2. Họ 2 — Truy vấn tập dữ liệu lớn (Filtering & Cursor Pagination)
- **Filtering trước khi phân trang (Slide 16):**
  - Dùng query parameters giới hạn rõ các trường có chỉ mục (không mở tự do mọi cột DB), ví dụ:
    ```http
    GET /v1/payment_intents?customer=cus_NffrFeUfNV2Hib&created[gte]=1735689600&limit=25
    ```
- **Cursor-based Pagination (Slide 15):**
  - Thay vì `page/offset` (dễ trùng hoặc bỏ sót bản ghi khi giao dịch phát sinh liên tục), Stripe dùng **con trỏ ổn định theo ID đối tượng** (`starting_after`, `ending_before`) kèm cờ `has_more`:
    ```json
    {
      "object": "list",
      "url": "/v1/charges",
      "has_more": true,
      "data": [ { "id": "ch_3Nabc..." } ]
    }
    ```
  - **Trade-off (Slide 32):** Server tận dụng được index theo `(created, id)` nên tốc độ ổn định dù đọc trang sâu; đổi lại client không nhảy thẳng tới "trang 50" được và phải giữ cursor qua từng lần gọi.

### 2.3. Họ 3 — Quan hệ tài nguyên (Cross Reference, Selective Embedding & Association Resource)
- **Cross Reference mặc định (Slide 22–23):**
  - Một `PaymentIntent` chỉ lưu tham chiếu `"customer": "cus_NffrFeUfNV2Hib"` thay vì nhúng toàn bộ hồ sơ khách hàng, tránh trùng lặp và dữ liệu cũ.
- **Selective Embedding qua `expand[]` (Slide 23):**
  - Khi client cần hiển thị nhanh mà không muốn gọi thêm round-trip, có thể yêu cầu nhúng có chọn lọc:
    ```http
    GET /v1/payment_intents/pi_3Nxyz?expand[]=customer&expand[]=latest_charge
    ```
- **Association Resource cho quan hệ nhiều–nhiều có metadata (Slide 24, 26):**
  - Giữa `Subscription` và `Price` (gói giá) có nhiều thuộc tính riêng (`quantity`, `tax_rates`, `billing_thresholds`). Stripe mô hình hóa thành tài nguyên cầu nối độc lập **`SubscriptionItem`** (`/v1/subscription_items/{si_id}`) có CRUD riêng (`POST`, `GET`, `DELETE`), thay vì nhét mảng ID đơn giản.

### 2.4. Họ 4 — Bất đồng bộ (Long-Running Operations, Scheduled Jobs & Webhooks)
- **Long-Running Operations (Slide 12–13):**
  - Xuất báo cáo tài chính (Stripe Reporting API) tốn nhiều phút xử lý:
    1. `POST /v1/reporting/report_runs` → trả ngay đối tượng operation `{ "id": "frr_123", "status": "pending" }`.
    2. Client poll `GET /v1/reporting/report_runs/frr_123` (hoặc chờ webhook `reporting.report_run.succeeded`).
    3. Khi `"status": "succeeded"`, đối tượng chứa `result.url` để tải file CSV mà không giữ kết nối HTTP mở.
- **Rerunnable / Scheduled Jobs (Slide 27):**
  - `SubscriptionSchedule` (`/v1/subscription_schedules`) tách **cấu hình lịch chu kỳ** khỏi **các lần thực thi (`Invoice` / `PaymentIntent`)** sinh ra theo từng kỳ.
- **Webhooks Push (Slide 28–29):**
  - Khi thanh toán hoàn tất hoặc hoàn tiền, Stripe đẩy sự kiện (`payment_intent.succeeded`, `charge.refunded`) tới callback URL của merchant kèm:
    - Mã sự kiện duy nhất `evt_...` (cố định qua mọi lần retry để receiver chống xử lý trùng).
    - Header `Stripe-Signature: t=<timestamp>,v1=<hmac_sha256>` để xác thực nguồn gửi và chống replay attack.
    - Chính sách retry tự động lên đến 3 ngày (at-least-once delivery) nếu endpoint merchant trả non-2xx hoặc timeout.

### 2.5. Họ 5 — Bền vững (Resilience: Idempotency Key & Retry/Backoff)
- **Request Deduplication (Slide 30):**
  - Mọi request `POST` tạo giao dịch đều hỗ trợ header `Idempotency-Key: <uuid>`.
  - Stripe lưu `(key, request_params, response)` trong 24 giờ:
    - Gửi lại cùng key + cùng payload → trả lại đúng response gốc, **không trừ tiền hai lần**.
    - Gửi lại cùng key + khác payload → trả lỗi `400 IdempotencyError` để chặn nhầm lẫn từ client.
- **Retry với Exponential Backoff & Jitter (Slide 31):**
  - Các SDK chính thức của Stripe chỉ retry các lỗi tạm thời (network error, `409 lock`, `429 Too Many Requests`, `5xx`), **không** retry mù quáng lỗi `400/401/403/404`.
  - Tôn trọng header `Retry-After` và header riêng `Stripe-Should-Retry: true|false`, áp dụng exponential backoff kèm random jitter và giới hạn số lần thử.

---

## 3. Các Anti-Pattern tồn tại trong Stripe API & Đề xuất cải thiện

Dù rất mạnh về vận hành và resilience, Stripe API vẫn có **3 anti-pattern đáng chú ý** khi đối chiếu với chuẩn REST và *API Design Patterns* (JJ Geewax):

### Anti-pattern 1 — Dùng `POST` để cập nhật một phần thay vì `PATCH` (và dùng form-encoded thay vì JSON)
- **Dẫn chứng thực tế:**
  ```http
  POST /v1/customers/cus_NffrFeUfNV2Hib
  Content-Type: application/x-www-form-urlencoded

  description=VIP+Customer&metadata[tier]=gold
  ```
- **Vì sao là anti-pattern (Slide 6, 10, 38):**
  - Theo chuẩn HTTP (RFC 9110) và Geewax, `PATCH` (JSON Merge Patch / Field Mask) mới là phương thức biểu đạt **cập nhật một phần**, còn `POST` trên item URI dễ gây nhầm với tạo mới hoặc custom action.
  - Ngoài ra, dùng `application/x-www-form-urlencoded` cho request body trong khi response lại là `application/json` tạo bất đối xứng về kiểu dữ liệu (mọi giá trị số/boolean phải ép sang chuỗi, mảng/object lồng nhau phải mã hóa bằng ngoặc vuông `items[0][price]=...`).
- **Hướng cải thiện:**
  - Chuyển endpoint cập nhật một phần sang `PATCH /v1/customers/{id}` với `Content-Type: application/merge-patch+json` (hoặc hỗ trợ `update_mask`), đồng bộ request & response ở định dạng JSON.

### Anti-pattern 2 — Custom Methods dùng dấu `/` thay vì dấu `:`, lẫn vào không gian tên sub-resource
- **Dẫn chứng thực tế:**
  ```http
  POST /v1/payment_intents/{id}/confirm
  POST /v1/payment_intents/{id}/cancel
  POST /v1/invoices/{id}/pay
  ```
- **Vì sao là anti-pattern (Slide 11):**
  - Theo quy ước Google AIP-136 / JJ Geewax, custom method nên tách biệt rõ bằng dấu hai chấm (`POST /v1/payment_intents/{id}:confirm`).
  - Dùng dấu `/` khiến động từ (`confirm`, `cancel`, `pay`) nằm chung cấp đường dẫn với tài nguyên con (`GET /v1/customers/{id}/sources`). Khi API mở rộng, rất dễ phát sinh xung đột đặt tên giữa hành động và sub-resource, đồng thời khó sinh tự động routing/documentation phân biệt action vs resource.
- **Hướng cải thiện:**
  - Áp dụng quy ước `POST /v1/payment_intents/{id}:confirm` và `POST /v1/payment_intents/{id}:cancel` cho phiên bản API mới (`v2`).

### Anti-pattern 3 — Không hỗ trợ Partial Retrieval (`fields` / Field Mask) để cắt giảm payload
- **Dẫn chứng thực tế:**
  - Gọi `GET /v1/payment_intents/{id}` hoặc `GET /v1/invoices/{id}` luôn trả về toàn bộ object lớn (thường 40–80 trường kèm nhiều khối metadata lồng nhau), dù client chỉ cần `{ "id", "status", "amount" }`.
  - Stripe chỉ có `expand[]` (làm payload **phình to hơn**), không có tham số `?fields=id,status,amount`.
- **Vì sao là anti-pattern (Slide 9, 32):**
  - Tăng kích thước response, lãng phí băng thông (đặc biệt trên mobile hoặc khi poll danh sách lớn `limit=100`), và tăng chi phí serialize/deserialize ở cả server lẫn client.
- **Hướng cải thiện:**
  - Bổ sung tham số truy vấn `?fields=id,status,amount` (Field Mask) kết hợp kiểm tra allowlist tên trường hợp lệ, giữ mặc định trả đầy đủ để đảm bảo tương thích ngược.

---

## 4. Đánh giá tổng kết về tác động hiệu năng & Trade-off (Slide 32)

| Thiết kế của Stripe | Lợi ích đạt được | Chi phí / Đánh đổi phải trả |
| :--- | :--- | :--- |
| Cursor pagination (`starting_after`) | Tránh lệch trang & truy vấn DB ổn định trên hàng triệu giao dịch | Không nhảy trực tiếp tới số trang tùy ý; không có `total_count` chính xác miễn phí |
| `Idempotency-Key` lưu 24 giờ | An toàn tuyệt đối khi retry thanh toán, không trừ tiền trùng | Tốn lưu trữ/TTL store tốc độ cao và phải xử lý khóa đồng thời (concurrent lock `409`) |
| Webhook ký HMAC + retry 3 ngày | Giảm tải polling, phản ứng gần thời gian thực | Server phải duy trì hàng đợi retry/DLQ; merchant bắt buộc lưu `event_id` chống xử lý trùng |
| Thiếu Field Mask (`fields`) | Dễ cache cấu trúc object đồng nhất | Payload JSON lớn, tốn băng thông khi đọc danh sách nhiều bản ghi |
