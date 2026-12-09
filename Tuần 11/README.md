# Tuần 11–12 — API Design Patterns

Theo slide [SOA - B11-12 - API-Design-Patterns.pdf](SOA%20-%20B11-12%20-%20API-Design-Patterns.pdf).

## 1. Bài tập về nhà (Slide 40) — Phân tích API công khai
- Báo cáo chi tiết: [Stripe_API_Design_Patterns_Analysis.md](Bai1_API_Analysis/Stripe_API_Design_Patterns_Analysis.md)
- Nội dung:
  - Phân tích **Stripe REST API (`v1`)** theo đầy đủ 5 họ pattern trong bài giảng: CRUD lõi, Truy vấn & Phân trang cursor, Quan hệ tài nguyên (`expand[]`, `SubscriptionItem`), Bất đồng bộ (Long-running Reporting API, Scheduled Jobs, Webhooks), và Bền vững (`Idempotency-Key`, Exponential Backoff + Jitter + `Retry-After`).
  - Chỉ ra **3 anti-pattern** cụ thể kèm dẫn chứng endpoint và hướng khắc phục: dùng `POST` form-encoded thay vì `PATCH` JSON để cập nhật một phần; custom method dùng `/` thay vì `:` lẫn với sub-resource; thiếu Field Mask (`?fields=...`) để cắt giảm payload.
