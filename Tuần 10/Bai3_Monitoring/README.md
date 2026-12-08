# Bài 3 — Giám sát Flask API với Prometheus & Grafana (Monitoring)

## Kiến trúc triển khai
- [app.py](app.py): Flask API tích hợp `prometheus_flask_exporter` (expose `GET /metrics` với histogram buckets chọn sẵn `0.005..5.0s`, gom theo `endpoint` để tránh cardinality cao) + JSON structured logging gắn `X-Request-ID`.
- [prometheus/prometheus.yml](prometheus/prometheus.yml): cấu hình scrape `flask-api` tại `/metrics` mỗi `10s`, nạp alert rules từ [prometheus/rules/alert.yml](prometheus/rules/alert.yml).
- [prometheus/rules/alert.yml](prometheus/rules/alert.yml): 2 alert rules dựa trên SLO:
  - `ApiP95High`: cảnh báo khi `p95 latency > 1s` liên tục trong `5m`.
  - `ApiHigh5xxErrorRate`: cảnh báo khi tỉ lệ lỗi `5xx > 5%` trong `5m`.
- [grafana/dashboards/red_dashboard.json](grafana/dashboards/red_dashboard.json): dashboard Grafana tự động provisioning với **4 panel RED**:
  1. **Rate**: lưu lượng request/s (Tổng, GET, POST).
  2. **Errors**: tỉ lệ lỗi 5xx & 4xx (%) kèm đường ngưỡng 5%.
  3. **Duration**: phân vị độ trễ p50 / p95 / p99 (giây) kèm đường ngưỡng SLO 1.0s (`ApiP95High`).
  4. **RED Breakdown**: phân bố request/s theo HTTP status code (`200`, `201`, `404`, `500`).
- [docker-compose.yml](docker-compose.yml): chạy trọn bộ `app` + `prometheus` + `grafana` bằng 1 lệnh.

## Định nghĩa SLI / SLO & Error Budget (tham khảo Slide 19)
- **SLI Availability**: tỉ lệ request không trả `5xx` trên tổng số request (`1 - 5xx / total`).
- **SLI Latency**: `p95` của `flask_http_request_duration_seconds_bucket`.
- **SLO (cửa sổ 30 ngày)**:
  - Availability ≥ `99.9%` → **Error budget tối đa**: `43.2 phút / 30 ngày`.
  - Latency `p95 ≤ 1.0s` cho `99%` khoảng đo 5 phút.
- **Chính sách Error Budget**: nếu tiêu thụ hết budget, đóng băng feature release mới và ưu tiên khắc phục độ tin cậy / tối ưu bottleneck.

## Kết quả chạy thực tế (Prometheus 2.55.1 + Grafana 11.3.1)
- Unit tests (`pytest`): `2/2 passed` ([tests/test_metrics.py](tests/test_metrics.py)).
- Đã chạy thực tế Flask API (`:8000`) + Prometheus (`:9090`, target `flask-api` trạng thái `up`) + Grafana (`:3000`), sinh 55 giây traffic mẫu bằng [generate_traffic.py](generate_traffic.py) (`{200: 224, 201: 64, 404: 21, 500: 21}`), log truy vấn lưu tại [prometheus_verification.json](prometheus_verification.json).

### Dashboard Grafana (4 panel RED — xuất PNG)
![Grafana RED Dashboard](grafana_red_dashboard.png)

### Prometheus Alert Rules đang kích hoạt (`ApiP95High` & `ApiHigh5xxErrorRate`)
![Prometheus Alerts](prometheus_alerts.png)

## Cách chạy bằng Docker Compose
```bash
docker compose up --build
# Flask API:  http://localhost:8000/metrics
# Prometheus: http://localhost:9090
# Grafana:    http://localhost:3000 (admin / admin)
python generate_traffic.py --url http://127.0.0.1:8000 --duration 60 --rps 6
```
