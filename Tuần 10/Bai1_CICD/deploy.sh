#!/usr/bin/env bash
# Script deploy trên VM Ubuntu với kiểm tra readiness và tự động rollback khi lỗi.
# Sử dụng: /opt/api/deploy.sh <IMAGE_REPO> <GIT_SHA>
set -euo pipefail

IMAGE_REPO="${1:?Missing IMAGE_REPO (e.g. ghcr.io/owner/repo/week10-flask-api)}"
NEW_SHA="${2:?Missing GIT_SHA}"
CONTAINER_NAME="week10-flask-api"
PORT="8000"
NEW_IMAGE="${IMAGE_REPO}:${NEW_SHA}"

OLD_IMAGE=""
if docker ps -a --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
  OLD_IMAGE=$(docker inspect --format='{{.Config.Image}}' "${CONTAINER_NAME}")
fi

echo "[deploy] Pulling immutable image ${NEW_IMAGE}..."
docker pull "${NEW_IMAGE}"

rollback() {
  echo "[deploy] Healthcheck failed! Rolling back..."
  docker rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
  if [[ -n "${OLD_IMAGE}" ]]; then
    docker run -d --name "${CONTAINER_NAME}" --restart unless-stopped \
      -p "${PORT}:8000" "${OLD_IMAGE}"
    echo "[deploy] Rolled back to ${OLD_IMAGE}"
  fi
  exit 1
}

docker rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
docker run -d --name "${CONTAINER_NAME}" --restart unless-stopped \
  -e APP_VERSION="${NEW_SHA}" \
  -p "${PORT}:8000" "${NEW_IMAGE}"

echo "[deploy] Waiting for /readyz..."
for i in $(seq 1 15); do
  if curl -fsS "http://127.0.0.1:${PORT}/readyz" >/dev/null; then
    echo "[deploy] Smoke test /healthz..."
    curl -fsS "http://127.0.0.1:${PORT}/healthz"
    echo ""
    echo "[deploy] Deploy succeeded: ${NEW_IMAGE}"
    exit 0
  fi
  sleep 1
done

rollback
