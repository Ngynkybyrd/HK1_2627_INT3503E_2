# Tuần 10 — Service Operation: Change Strategy, Security & Monitoring

Tổng hợp 3 bài tập thực hành Tuần 10 (theo slide [SOA-B10 - Service_Operation.pptx.pdf](SOA-B10%20-%20Service_Operation.pptx.pdf), trang 23).

## Bài 1 — CI/CD cho Flask API (Change Strategy)
- Thư mục: [Bai1_CICD/](Bai1_CICD/)
- Workflow GitHub Actions: [.github/workflows/week10-bai1-ci.yml](../.github/workflows/week10-bai1-ci.yml)
- Nội dung:
  - Flask API với `GET /healthz`, `GET /readyz`, `GET /items`, `POST /items` và bộ unit test `pytest` (`5/5 passed`).
  - `Dockerfile` multi-stage (`python:3.12-slim`), chạy non-root (`65532:65532`) với `gunicorn` và `HEALTHCHECK`.
  - GitHub Actions tự động chạy `pytest` → build Docker image tag theo `git SHA` (`ghcr.io/<repo>/week10-flask-api:<sha>`) → smoke-test container (`/healthz`, `/readyz`) → push lên GHCR (và job `deploy` tùy chọn qua SSH dùng [deploy.sh](Bai1_CICD/deploy.sh)).

## Bài 2 — Bảo mật Flask API với 4 lớp bảo vệ (Security)
- Thư mục: [Bai2_Security/](Bai2_Security/)
- Nội dung:
  - API Auth (`POST /api/auth/login`, `GET /api/me`) + CRUD (`/api/items`) dùng SQLite parameterized query và kiểm tra ownership chống BOLA (OWASP API1).
  - 4 lớp bảo vệ: Secrets từ biến môi trường (`os.environ`, `DEBUG=False`) + `Flask-Talisman` (HTTPS/HSTS/CSP/`nosniff`/`DENY`/`no-store`) + `Flask-Limiter` (key theo JWT `sub` đã verify hoặc IP, hỗ trợ Redis qua `docker-compose.yml`) + JWT `HS256` & `Pydantic` validation (`extra="forbid"`).
  - Kiểm thử tự động `pytest` (`6/6 passed`) và kiểm thử thực tế bằng `curl` trên HTTPS ([curl_verification_output.txt](Bai2_Security/curl_verification_output.txt)).
