# Bài 2 — Bảo mật Flask API với 4 lớp bảo vệ (Security)

## Kiến trúc API (kế thừa mô hình Auth + CRUD từ Buổi 6)
- **Authentication**: `POST /api/auth/login` xác thực mật khẩu hash bằng `scrypt` (SQLite parameterized queries — chống SQLi), cấp JWT `HS256` kèm `sub`, `email`, `roles`, `iat`, `exp`.
- **CRUD & Ownership AuthZ (chống BOLA — OWASP API1)**:
  - `GET /api/me` (không trả `password_hash` — chống OWASP API3)
  - `GET /api/items`, `POST /api/items`, `GET /api/items/<id>`, `PUT /api/items/<id>`, `DELETE /api/items/<id>`

## 4 lớp bảo vệ đã tích hợp trong [app_secure.py](app_secure.py)
1. **Secrets & Hardening**: đọc `JWT_SECRET` từ biến môi trường (fail-closed nếu thiếu), tắt `DEBUG`, giới hạn `MAX_CONTENT_LENGTH = 64 KB`, mẫu cấu hình trong [.env.example](.env.example).
2. **HTTPS & Security Headers (`Flask-Talisman`)**: `force_https=True`, `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `Content-Security-Policy: default-src 'none'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, và `Cache-Control: no-store, private` cho các route `/api/*`.
3. **Rate Limiting (`Flask-Limiter`)**: định danh theo `u:<sub_da_verify>` (sau khi verify JWT) hoặc `ip:<remote_addr>`; bật `headers_enabled=True` (`X-RateLimit-*`, `Retry-After`); áp dụng `5/minute;20/hour` cho `/api/auth/login` và `10/minute` cho `POST /api/items` (có [docker-compose.yml](docker-compose.yml) với Redis cho production).
4. **JWT Verification + Input Validation (`Pydantic v2`)**: allowlist thuật toán `HS256`, bắt buộc `sub` + `exp`, validate kiểu/độ dài/miền giá trị và `extra="forbid"` chống mass assignment.

## Kết quả kiểm thử
- Unit tests (`pytest`): `6/6 passed` ([tests/test_security.py](tests/test_security.py)).
- Kiểm thử thực tế bằng `curl` trên HTTPS ([verify_curl.ps1](verify_curl.ps1)), log đầy đủ lưu tại [curl_verification_output.txt](curl_verification_output.txt):
  - Không token / sai chữ ký → `401 Unauthorized`
  - `GET /api/me` → `200 OK` kèm đầy đủ HSTS, CSP, `nosniff`, `DENY`, `no-store`
  - Payload sai / chèn `owner_id` → `400 Bad Request`
  - Payload hợp lệ → `201 Created`
  - Bob đọc item của Alice → `403 Forbidden` (chặn BOLA)
  - Gửi quá 10 req/phút vào `POST /api/items` → `429 Too Many Requests` + `Retry-After`

## Cách chạy cục bộ
```powershell
$env:JWT_SECRET="replace-with-a-random-32-byte-secret-key"
$env:FORCE_HTTPS="true"
..\.venv\Scripts\python.exe app_secure.py
# Ở cửa sổ khác:
.\verify_curl.ps1
```
