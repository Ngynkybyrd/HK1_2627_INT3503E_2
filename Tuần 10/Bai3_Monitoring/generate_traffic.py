"""Sinh lưu lượng mẫu (2xx, 4xx, 5xx, slow latency) cho Prometheus scrape và hiển thị trên Grafana RED."""

import argparse
import concurrent.futures
import random
import time

import requests


def send_one(base_url: str, phase: str) -> int:
    roll = random.random()
    try:
        if phase == "spike" and roll < 0.25:
            r = requests.get(f"{base_url}/api/slow?delay={random.uniform(1.05, 1.45):.2f}", timeout=5)
        elif roll < 0.50:
            r = requests.get(f"{base_url}/api/orders", timeout=5)
        elif roll < 0.72:
            r = requests.post(
                f"{base_url}/api/orders",
                json={"item": f"Order-{random.randint(100, 999)}", "amount": random.randint(50, 500) * 1000},
                timeout=5,
            )
        elif roll < 0.84:
            r = requests.get(f"{base_url}/api/orders/1", timeout=5)
        elif roll < 0.91:
            r = requests.get(f"{base_url}/api/orders/99999", timeout=5)  # 404
        elif roll < 0.96:
            r = requests.get(f"{base_url}/api/fail", timeout=5)  # 500
        else:
            r = requests.get(f"{base_url}/api/slow?delay={random.uniform(0.35, 0.75):.2f}", timeout=5)
        return r.status_code
    except requests.RequestException:
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate mixed HTTP traffic for Week 10 Bài 3.")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--duration", type=int, default=45, help="Total duration in seconds")
    parser.add_argument("--rps", type=float, default=6.0, help="Approx requests per second")
    args = parser.parse_args()

    started = time.time()
    counts: dict[int, int] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futures = []
        while time.time() - started < args.duration:
            elapsed = time.time() - started
            # Include a brief latency spike in the middle so p95 crosses the 1.0s threshold visually
            phase = "spike" if (args.duration * 0.45 <= elapsed <= args.duration * 0.80) else "normal"
            futures.append(pool.submit(send_one, args.url, phase))
            time.sleep(1.0 / max(args.rps, 0.5))

        for fut in concurrent.futures.as_completed(futures):
            code = fut.result()
            counts[code] = counts.get(code, 0) + 1

    print("Traffic summary:", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()
