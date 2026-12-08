# Tuần 10 — Service Operation: Change Strategy, Security & Monitoring

Tổng hợp 3 bài tập thực hành Tuần 10 (theo slide [SOA-B10 - Service_Operation.pptx.pdf](SOA-B10%20-%20Service_Operation.pptx.pdf), trang 23).

## Bài 1 — CI/CD cho Flask API (Change Strategy)
- Thư mục: [Bai1_CICD/](Bai1_CICD/)
- Workflow GitHub Actions: [.github/workflows/week10-bai1-ci.yml](../.github/workflows/week10-bai1-ci.yml)
- Nội dung:
  - Flask API với `GET /healthz`, `GET /readyz`, `GET /items`, `POST /items` và bộ unit test `pytest` (`5/5 passed`).
  - `Dockerfile` multi-stage (`python:3.12-slim`), chạy non-root (`65532:65532`) với `gunicorn` và `HEALTHCHECK`.
  - GitHub Actions tự động chạy `pytest` → build Docker image tag theo `git SHA` (`ghcr.io/<repo>/week10-flask-api:<sha>`) → smoke-test container (`/healthz`, `/readyz`) → push lên GHCR (và job `deploy` tùy chọn qua SSH dùng [deploy.sh](Bai1_CICD/deploy.sh)).
