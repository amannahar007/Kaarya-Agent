"""
Concurrent load test for Dukaan Voice backend (crowd-read cache & rate-limit verification).

Usage:
  python scripts/load_test.py --base-url http://127.0.0.1:8000 --concurrency 25 --requests 150
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from collections import Counter

import httpx


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


async def run_load(base_url: str, concurrency: int, total_requests: int) -> int:
    base = base_url.rstrip("/")
    limits = httpx.Limits(max_connections=concurrency + 10, max_keepalive_connections=concurrency)

    async with httpx.AsyncClient(base_url=base, limits=limits, timeout=10.0) as client:
        pre_health = (await client.get("/health")).json()
        print("Pre-test /health cache:", pre_health.get("cache"))

        sem = asyncio.Semaphore(concurrency)
        latencies_ms: list[float] = []
        statuses: Counter[tuple[str, int]] = Counter()

        async def worker(i: int) -> None:
            endpoint = "/api/dashboard" if i % 4 != 0 else "/api/audit"
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(endpoint)
                    statuses[(endpoint, resp.status_code)] += 1
                except Exception:
                    statuses[(endpoint, 0)] += 1
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t_start = time.perf_counter()
        await asyncio.gather(*(worker(i) for i in range(total_requests)))
        elapsed = time.perf_counter() - t_start

        # Burst test on /api/session/token to verify rate limit engages cleanly under abuse
        token_statuses: Counter[int] = Counter()
        for _ in range(10):
            r = await client.post("/api/session/token")
            token_statuses[r.status_code] += 1

        post_health = (await client.get("/health")).json()
        print("Post-test /health cache:", post_health.get("cache"))

    latencies_ms.sort()
    rps = total_requests / elapsed if elapsed > 0 else 0.0
    print("\n--- Load Test Results (Real Measured) ---")
    print(f"Target: {base} | Requests: {total_requests} | Concurrency: {concurrency}")
    print(f"Elapsed: {elapsed:.2f}s | Throughput: {rps:.1f} req/s")
    print(
        f"Latency ms: p50={_percentile(latencies_ms, 50):.1f} "
        f"p95={_percentile(latencies_ms, 95):.1f} "
        f"p99={_percentile(latencies_ms, 99):.1f} "
        f"max={latencies_ms[-1]:.1f}"
    )
    print("Read statuses:", dict(statuses))
    print("Token burst statuses (10 rapid POST /api/session/token):", dict(token_statuses))

    ok_reads = sum(cnt for (_, code), cnt in statuses.items() if code == 200)
    return 0 if ok_reads == total_requests else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--requests", type=int, default=120)
    args = parser.parse_args()
    return asyncio.run(run_load(args.base_url, args.concurrency, args.requests))


if __name__ == "__main__":
    sys.exit(main())
