# Tuần 11–12 — API Design Patterns

Theo slide [SOA - B11-12 - API-Design-Patterns.pdf](SOA%20-%20B11-12%20-%20API-Design-Patterns.pdf).

## 1. Bài tập về nhà (Slide 40) — Phân tích API công khai
- Báo cáo chi tiết: [Stripe_API_Design_Patterns_Analysis.md](Bai1_API_Analysis/Stripe_API_Design_Patterns_Analysis.md)
- Nội dung:
  - Phân tích **Stripe REST API (`v1`)** theo đầy đủ 5 họ pattern trong bài giảng: CRUD lõi, Truy vấn & Phân trang cursor, Quan hệ tài nguyên (`expand[]`, `SubscriptionItem`), Bất đồng bộ (Long-running Reporting API, Scheduled Jobs, Webhooks), và Bền vững (`Idempotency-Key`, Exponential Backoff + Jitter + `Retry-After`).
  - Chỉ ra **3 anti-pattern** cụ thể kèm dẫn chứng endpoint và hướng khắc phục: dùng `POST` form-encoded thay vì `PATCH` JSON để cập nhật một phần; custom method dùng `/` thay vì `:` lẫn với sub-resource; thiếu Field Mask (`?fields=...`) để cắt giảm payload.

## 2. Hands-on & Demo Webhook Thanh toán (Slide 33–34)
- Thư mục: [Bai2_Webhook_Demo/](Bai2_Webhook_Demo/)
- Thiết kế đặc tả (Slide 33 a/b/c): [DESIGN.md](Bai2_Webhook_Demo/DESIGN.md)
- Demo chạy thật (Slide 34): [receiver.py](Bai2_Webhook_Demo/receiver.py), [sender.py](Bai2_Webhook_Demo/sender.py), [run_demo.py](Bai2_Webhook_Demo/run_demo.py)
- Kết quả kiểm thử: `pytest` **3/3 passed** ([tests/test_webhook.py](Bai2_Webhook_Demo/tests/test_webhook.py)) và log chạy thực tế ([demo_output.txt](Bai2_Webhook_Demo/demo_output.txt)): `500` → backoff & retry `200` → duplicate `200 (duplicate_ignored)` → sai chữ ký `401 (không retry)`, doanh thu chỉ cộng đúng 1 lần (`500,000 VND`).
