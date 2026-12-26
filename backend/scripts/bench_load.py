"""Pure-stdlib concurrent load & thread-safety benchmark using FastAPI TestClient.

Exercises mixed /routes/search and /routes/simulate requests across 8 worker
threads with both cold/unique keys and warm/repeated keys, verifies zero
non-200 responses, confirms /metrics counter deltas align with issued requests,
and prints a Markdown summary table with measured throughput, p50/p95 latency,
and cache hit rate.
"""

from __future__ import annotations

import concurrent.futures
import math
import platform
import random
import re
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app, metrics_registry, response_cache

WORKERS = 8
COLD_REQUESTS = 48  # 24 unique /routes/search + 24 unique /routes/simulate
WARM_REQUESTS = 48  # 24 repeated /routes/search + 24 repeated /routes/simulate
BASE_DATE = date(2026, 12, 1)

CORRIDORS: tuple[tuple[str, str], ...] = (
    ("NDLS", "BGP"),
    ("NDLS", "HWH"),
    ("NDLS", "PNBE"),
    ("PNBE", "HWH"),
)
SEASONS: tuple[str, ...] = ("normal", "fog")
CLASSES: tuple[str, ...] = ("SL", "3A", "2A")
TRAINS: tuple[str, ...] = ("12310", "12302", "12304", "12394")

_SAMPLE_RE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+([0-9.eE+-]+)$')
_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="([^"]*)"')
_thread_local = threading.local()


def _get_client() -> TestClient:
    client = getattr(_thread_local, "client", None)
    if client is None:
        client = TestClient(app)
        _thread_local.client = client
    return client


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = min(len(ordered) - 1, lo + 1)
    frac = rank - lo
    return ordered[lo] + frac * (ordered[hi] - ordered[lo])


def _parse_metrics(text: str) -> dict[str, list[tuple[dict[str, str], float]]]:
    parsed: dict[str, list[tuple[dict[str, str], float]]] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _SAMPLE_RE.match(line)
        if not match:
            continue
        name, raw_labels, raw_val = match.groups()
        labels = dict(_LABEL_RE.findall(raw_labels or ""))
        parsed.setdefault(name, []).append((labels, float(raw_val)))
    return parsed


def _metric_val(
    parsed: dict[str, list[tuple[dict[str, str], float]]],
    name: str,
    **expected_labels: str,
) -> float:
    for labels, val in parsed.get(name, []):
        if labels == expected_labels:
            return val
    return 0.0


def _build_workloads() -> tuple[list[tuple[str, str, dict[str, Any]]], list[tuple[str, str, dict[str, Any]]]]:
    rng = random.Random(2026)

    cold: list[tuple[str, str, dict[str, Any]]] = []
    for i in range(COLD_REQUESTS // 2):
        src, dst = CORRIDORS[i % len(CORRIDORS)]
        travel_date = (BASE_DATE + timedelta(days=i)).isoformat()
        cold.append(
            (
                "search",
                "/routes/search",
                {
                    "source": src,
                    "dest": dst,
                    "date": travel_date,
                    "travel_class": CLASSES[i % len(CLASSES)],
                    "season": SEASONS[i % len(SEASONS)],
                },
            )
        )
    for i in range(COLD_REQUESTS // 2):
        cold.append(
            (
                "simulate",
                "/routes/simulate",
                {
                    "train_no": TRAINS[i % len(TRAINS)],
                    "season": SEASONS[i % len(SEASONS)],
                    "layover_min": 30 + i * 5,
                    "trials": 1000,
                    "seed": 42 + i,
                },
            )
        )
    rng.shuffle(cold)

    # Warm pool repeats a small subset of keys already primed during the cold phase.
    warm_search_pool = [item for item in cold if item[0] == "search"][:4]
    warm_sim_pool = [item for item in cold if item[0] == "simulate"][:4]
    warm: list[tuple[str, str, dict[str, Any]]] = []
    for i in range(WARM_REQUESTS // 2):
        warm.append(warm_search_pool[i % len(warm_search_pool)])
        warm.append(warm_sim_pool[i % len(warm_sim_pool)])
    rng.shuffle(warm)

    return cold, warm


def _execute_item(item: tuple[str, str, dict[str, Any]]) -> tuple[str, int, float]:
    group, path, params = item
    client = _get_client()
    t0 = time.perf_counter()
    resp = client.get(path, params=params)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return group, resp.status_code, elapsed_ms


def _run_phase(
    executor: concurrent.futures.ThreadPoolExecutor,
    items: list[tuple[str, str, dict[str, Any]]],
) -> tuple[list[tuple[str, int, float]], float]:
    t0 = time.perf_counter()
    futures = [executor.submit(_execute_item, item) for item in items]
    results = [f.result() for f in concurrent.futures.as_completed(futures)]
    wall_sec = time.perf_counter() - t0
    return results, wall_sec


def main() -> int:
    if not response_cache.enabled:
        raise RuntimeError(
            "Cache is disabled (CACHE_TTL_SEC=0 or CACHE_MAX_SIZE=0). Enable caching before benchmarking."
        )

    response_cache.clear()
    metrics_registry.reset()

    cold_items, warm_items = _build_workloads()
    total_issued = len(cold_items) + len(warm_items)
    expected_search = sum(1 for g, _, _ in cold_items + warm_items if g == "search")
    expected_sim = sum(1 for g, _, _ in cold_items + warm_items if g == "simulate")

    with TestClient(app) as main_client:
        # Prime app middleware/portal once (excluded from phase metrics snapshot).
        warm_health = main_client.get("/health")
        assert warm_health.status_code == 200
        before_metrics = _parse_metrics(main_client.get("/metrics").text)

        before_search_2xx = _metric_val(
            before_metrics, "rail_router_http_requests_total", route_group="search", status_class="2xx"
        )
        before_sim_2xx = _metric_val(
            before_metrics, "rail_router_http_requests_total", route_group="simulate", status_class="2xx"
        )
        before_hits = _metric_val(before_metrics, "rail_router_cache_hits_total")
        before_misses = _metric_val(before_metrics, "rail_router_cache_misses_total")

        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as executor:
            cold_results, cold_wall = _run_phase(executor, cold_items)
            cold_cache = main_client.get("/health").json()["cache"]

            warm_results, warm_wall = _run_phase(executor, warm_items)
            after_cache = main_client.get("/health").json()["cache"]

        after_metrics = _parse_metrics(main_client.get("/metrics").text)

    all_results = cold_results + warm_results
    non_200 = [r for r in all_results if r[1] != 200]
    if non_200:
        raise RuntimeError(f"Detected {len(non_200)} unexpected non-200 responses: {non_200[:5]}")

    search_delta = int(
        _metric_val(
            after_metrics, "rail_router_http_requests_total", route_group="search", status_class="2xx"
        )
        - before_search_2xx
    )
    sim_delta = int(
        _metric_val(
            after_metrics, "rail_router_http_requests_total", route_group="simulate", status_class="2xx"
        )
        - before_sim_2xx
    )
    hits_delta = int(_metric_val(after_metrics, "rail_router_cache_hits_total") - before_hits)
    misses_delta = int(_metric_val(after_metrics, "rail_router_cache_misses_total") - before_misses)

    if search_delta != expected_search:
        raise RuntimeError(f"/metrics search delta mismatch: expected {expected_search}, got {search_delta}")
    if sim_delta != expected_sim:
        raise RuntimeError(f"/metrics simulate delta mismatch: expected {expected_sim}, got {sim_delta}")
    if hits_delta + misses_delta != total_issued:
        raise RuntimeError(
            f"/metrics cache delta mismatch: hits({hits_delta}) + misses({misses_delta}) != {total_issued}"
        )

    cold_lat = [r[2] for r in cold_results]
    warm_lat = [r[2] for r in warm_results]
    search_lat = [r[2] for r in all_results if r[0] == "search"]
    sim_lat = [r[2] for r in all_results if r[0] == "simulate"]
    all_lat = cold_lat + warm_lat
    total_wall = cold_wall + warm_wall

    cold_hits = int(cold_cache["hits"])
    cold_misses = int(cold_cache["misses"])
    cold_hit_rate = (cold_hits / (cold_hits + cold_misses)) * 100.0 if (cold_hits + cold_misses) else 0.0

    warm_hits = int(after_cache["hits"]) - cold_hits
    warm_misses = int(after_cache["misses"]) - cold_misses
    warm_hit_rate = (warm_hits / (warm_hits + warm_misses)) * 100.0 if (warm_hits + warm_misses) else 0.0

    total_hit_rate = (hits_delta / total_issued) * 100.0 if total_issued else 0.0

    cache_stats = response_cache.stats()
    print(
        f"Load benchmark environment: Python {platform.python_version()} | "
        f"{platform.system()} {platform.machine()} | workers={WORKERS} | "
        f"total_requests={total_issued} (cold={len(cold_items)}, warm={len(warm_items)}) | "
        f"cache_ttl_sec={cache_stats['ttl_sec']}, cache_max_size={cache_stats['max_size']}"
    )
    print(
        f"Harness: FastAPI TestClient in-process HTTP (per-thread client, mixed /routes/search & /routes/simulate)"
    )
    print()
    print("| Phase / Slice | Requests | Throughput (req/s) | p50 (ms) | p95 (ms) | Cache Hit Rate |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    print(
        f"| Cold / Unique | {len(cold_lat)} | {len(cold_lat) / cold_wall:.1f} | "
        f"{_percentile(cold_lat, 50):.2f} | {_percentile(cold_lat, 95):.2f} | {cold_hit_rate:.1f}% |"
    )
    print(
        f"| Warm / Repeated | {len(warm_lat)} | {len(warm_lat) / warm_wall:.1f} | "
        f"{_percentile(warm_lat, 50):.2f} | {_percentile(warm_lat, 95):.2f} | {warm_hit_rate:.1f}% |"
    )
    print(
        f"| Combined Total | {len(all_lat)} | {len(all_lat) / total_wall:.1f} | "
        f"{_percentile(all_lat, 50):.2f} | {_percentile(all_lat, 95):.2f} | {total_hit_rate:.1f}% |"
    )
    print(
        f"| `/routes/search` (all) | {len(search_lat)} | - | "
        f"{_percentile(search_lat, 50):.2f} | {_percentile(search_lat, 95):.2f} | - |"
    )
    print(
        f"| `/routes/simulate` (all) | {len(sim_lat)} | - | "
        f"{_percentile(sim_lat, 50):.2f} | {_percentile(sim_lat, 95):.2f} | - |"
    )
    print()
    print(
        f"Verification: non_200=0, metrics_delta(search={search_delta}/{expected_search}, "
        f"simulate={sim_delta}/{expected_sim}), cache_delta(hits={hits_delta}, misses={misses_delta})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
