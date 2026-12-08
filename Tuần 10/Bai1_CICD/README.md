# Bài 1 — CI/CD cho Flask API (Change Strategy)

## Thành phần triển khai
- [app.py](app.py): Flask API cung cấp `GET /healthz` (liveness), `GET /readyz` (readiness), `GET /items`, `POST /items`.
- [Dockerfile](Dockerfile): Multi-stage build (`python:3.12-slim`), cài phụ thuộc vào `/opt/venv`, chạy non-root (`USER 65532:65532`) bằng `gunicorn`, kèm `HEALTHCHECK`.
- [deploy.sh](deploy.sh): Script triển khai trên VM Ubuntu, kéo immutable image theo `git SHA`, kiểm tra `/readyz` và tự động rollback về image cũ nếu không đạt.
- [week10-bai1-ci.yml](../../.github/workflows/week10-bai1-ci.yml): GitHub Actions workflow gồm 3 giai đoạn:
  1. `test`: cài `requirements.txt` và chạy `pytest`.
  2. `publish`: build Docker image tag theo `${{ github.sha }}`, chạy smoke-test container (`/healthz`, `/readyz`), sau đó push lên GHCR (`ghcr.io/<repo>/week10-flask-api:<git-sha>`).
  3. `deploy` (tuỳ chọn khi bật `vars.ENABLE_VM_DEPLOY == 'true'` và cấu hình secrets `PROD_HOST`, `PROD_USER`, `SSH_KEY`): SSH lên VM chạy `/opt/api/deploy.sh`.

## Chạy kiểm thử cục bộ
```powershell
python -m venv ..\.venv
..\.venv\Scripts\python -m pip install -r requirements.txt
..\.venv\Scripts\python -m pytest -v tests
```

## Build & chạy container (khi có Docker)
```bash
SHA=$(git rev-parse HEAD)
docker build --build-arg APP_VERSION="$SHA" -t "week10-flask-api:$SHA" .
docker run -d --name week10-api -p 8000:8000 "week10-flask-api:$SHA"
curl -i http://127.0.0.1:8000/healthz
```
