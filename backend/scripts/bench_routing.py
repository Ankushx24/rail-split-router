"""Measured cold vs warm-cache latency benchmarks for routing and Monte Carlo endpoints."""

from __future__ import annotations

import math
import platform
import sys
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app, response_cache

COLD_RUNS = 20
WARM_RUNS = 50
BENCH_DATE = "2026-12-25"

WORKLOADS: list[tuple[str, str, dict[str, Any]]] = [
    (
        "Search `NDLS → BGP` (3A, fog)",
        "/routes/search",
        {"source": "NDLS", "dest": "BGP", "date": BENCH_DATE, "travel_class": "3A", "season": "fog"},
    ),
    (
        "Search `NDLS → HWH` (3A, fog)",
        "/routes/search",
        {"source": "NDLS", "dest": "HWH", "date": BENCH_DATE, "travel_class": "3A", "season": "fog"},
    ),
    (
        "Search `NDLS → PNBE` (3A, fog)",
        "/routes/search",
        {"source": "NDLS", "dest": "PNBE", "date": BENCH_DATE, "travel_class": "3A", "season": "fog"},
    ),
    (
        "Search `PNBE → HWH` (3A, normal)",
        "/routes/search",
        {"source": "PNBE", "dest": "HWH", "date": BENCH_DATE, "travel_class": "3A", "season": "normal"},
    ),
    (
        "Simulate `12310` (fog, 60m, 2000 trials)",
        "/routes/simulate",
        {"train_no": "12310", "season": "fog", "layover_min": 60, "trials": 2000, "seed": 42},
    ),
    (
        "Simulate `12310` (fog, 60m, 5000 trials)",
        "/routes/simulate",
        {"train_no": "12310", "season": "fog", "layover_min": 60, "trials": 5000, "seed": 42},
    ),
]


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = min(len(ordered) - 1, lo + 1)
    frac = rank - lo
    return ordered[lo] + frac * (ordered[hi] - ordered[lo])


def _measure(client: TestClient, path: str, params: dict[str, Any]) -> tuple[float, float, float, float]:
    cold_ms: list[float] = []
    for _ in range(COLD_RUNS):
        response_cache.clear()
        start = time.perf_counter()
        resp = client.get(path, params=params)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if resp.status_code != 200:
            raise RuntimeError(f"Benchmark request failed: {path} {params} -> {resp.status_code} {resp.text}")
        cold_ms.append(elapsed_ms)

    # Prime cache once, then measure warm hits.
    response_cache.clear()
    prime = client.get(path, params=params)
    if prime.status_code != 200:
        raise RuntimeError(f"Warm prime failed: {path} {params} -> {prime.status_code}")

    warm_ms: list[float] = []
    for _ in range(WARM_RUNS):
        start = time.perf_counter()
        resp = client.get(path, params=params)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if resp.status_code != 200:
            raise RuntimeError(f"Warm request failed: {path} {params} -> {resp.status_code}")
        warm_ms.append(elapsed_ms)

    stats = response_cache.stats()
    if stats["hits"] != WARM_RUNS:
        raise RuntimeError(
            f"Expected {WARM_RUNS} cache hits for {path}, got {stats['hits']} (stats={stats})"
        )

    return (
        _percentile(cold_ms, 50.0),
        _percentile(cold_ms, 95.0),
        _percentile(warm_ms, 50.0),
        _percentile(warm_ms, 95.0),
    )


def main() -> None:
    stats = response_cache.stats()
    if not response_cache.enabled:
        raise RuntimeError(
            "Cache is disabled (CACHE_TTL_SEC=0 or CACHE_MAX_SIZE=0). Enable caching before benchmarking."
        )

    print(
        f"Benchmark environment: Python {platform.python_version()} | "
        f"{platform.system()} {platform.machine()} | "
        f"cold_runs={COLD_RUNS}, warm_runs={WARM_RUNS}, "
        f"cache_ttl_sec={stats['ttl_sec']}, cache_max_size={stats['max_size']}"
    )
    print(f"Harness: FastAPI TestClient in-process HTTP round-trip (date={BENCH_DATE})")
    print()
    print("| Workload | Cold Median (ms) | Cold p95 (ms) | Warm Median (ms) | Warm p95 (ms) | Speedup |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")

    with TestClient(app) as client:
        # Warm up TestClient/middleware once before timing.
        warmup = client.get("/health")
        assert warmup.status_code == 200

        for label, path, params in WORKLOADS:
            cold_p50, cold_p95, warm_p50, warm_p95 = _measure(client, path, params)
            speedup = (cold_p50 / warm_p50) if warm_p50 > 0 else float("inf")
            print(
                f"| {label} | {cold_p50:.2f} | {cold_p95:.2f} | "
                f"{warm_p50:.2f} | {warm_p95:.2f} | {speedup:.1f}x |"
            )


if __name__ == "__main__":
    main()
