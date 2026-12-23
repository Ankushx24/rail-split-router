"""End-to-end API smoke check using FastAPI TestClient (zero hanging server processes)."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app, response_cache

SMOKE_DATE = "2026-12-25"
DEMO_CORRIDORS: tuple[tuple[str, str], ...] = (
    ("NDLS", "BGP"),
    ("NDLS", "HWH"),
    ("NDLS", "PNBE"),
    ("PNBE", "HWH"),
)
SEASONS: tuple[str, ...] = ("normal", "fog")
EXPECTED_CACHE_KEYS = {"entries", "hits", "misses", "hit_rate", "ttl_sec", "max_size"}


def _assert_timing_header(resp, label: str) -> float:
    assert "X-Process-Time-Ms" in resp.headers, f"{label}: missing X-Process-Time-Ms header"
    ms = float(resp.headers["X-Process-Time-Ms"])
    assert ms >= 0.0, f"{label}: negative X-Process-Time-Ms ({ms})"
    return ms


def run_smoke_check() -> None:
    response_cache.clear()
    checks_passed = 0

    with TestClient(app) as client:
        # 1. Health check & cache schema
        health_resp = client.get("/health")
        assert health_resp.status_code == 200, f"/health returned {health_resp.status_code}"
        _assert_timing_header(health_resp, "GET /health")
        health = health_resp.json()
        for field in (
            "status",
            "active_adapter",
            "data_source",
            "station_count",
            "train_count",
            "disclaimer",
            "cache",
        ):
            assert field in health, f"/health missing field '{field}'"
        assert health["status"] == "ok", f"Unexpected health status: {health['status']}"
        assert health["station_count"] > 0 and health["train_count"] > 0
        assert set(health["cache"].keys()) == EXPECTED_CACHE_KEYS
        print(
            f"[PASS] GET /health -> status=ok, adapter={health['active_adapter']}, "
            f"stations={health['station_count']}, trains={health['train_count']}"
        )
        checks_passed += 1

        # 2. Corridor overview & stations
        overview_resp = client.get("/corridor/overview")
        assert overview_resp.status_code == 200, f"/corridor/overview returned {overview_resp.status_code}"
        _assert_timing_header(overview_resp, "GET /corridor/overview")
        overview = overview_resp.json()
        assert overview.get("demo_corridors"), "/corridor/overview demo_corridors is empty"
        assert overview.get("station_count", 0) > 0 and overview.get("train_count", 0) > 0

        stations_resp = client.get("/stations")
        assert stations_resp.status_code == 200, f"/stations returned {stations_resp.status_code}"
        _assert_timing_header(stations_resp, "GET /stations")
        stations = stations_resp.json()
        assert isinstance(stations, list) and len(stations) > 0, "/stations returned empty data"
        print(
            f"[PASS] GET /corridor/overview & /stations -> "
            f"{len(overview['demo_corridors'])} demo corridors, {len(stations)} stations"
        )
        checks_passed += 1

        # 3. All 4 demo corridors x both seasons
        for source, dest in DEMO_CORRIDORS:
            for season in SEASONS:
                label = f"GET /routes/search {source}->{dest} ({season})"
                resp = client.get(
                    "/routes/search",
                    params={
                        "source": source,
                        "dest": dest,
                        "date": SMOKE_DATE,
                        "travel_class": "3A",
                        "season": season,
                    },
                )
                assert resp.status_code == 200, f"{label} returned {resp.status_code}: {resp.text}"
                ms = _assert_timing_header(resp, label)
                body = resp.json()
                assert body.get("count", 0) > 0, f"{label} returned zero journeys"
                print(
                    f"[PASS] {label} -> {body['count']} options ({ms:.2f} ms)"
                )
                checks_passed += 1

        # 4. Monte Carlo accuracy check (trials=4000, abs_diff <= 0.05)
        sim_params = {
            "train_no": "12310",
            "season": "fog",
            "layover_min": 60,
            "trials": 4000,
            "seed": 42,
        }
        sim_resp = client.get("/routes/simulate", params=sim_params)
        assert sim_resp.status_code == 200, f"/routes/simulate returned {sim_resp.status_code}"
        sim_ms = _assert_timing_header(sim_resp, "GET /routes/simulate")
        sim = sim_resp.json()
        assert sim["trials"] == 4000
        assert sim["abs_diff"] <= 0.05, f"abs_diff {sim['abs_diff']} exceeded 0.05"
        print(
            f"[PASS] GET /routes/simulate (12310, fog, 60m, 4000 trials) -> "
            f"analytical={sim['analytical_miss_prob']}, sim={sim['simulated_miss_prob']}, "
            f"abs_diff={sim['abs_diff']} ({sim_ms:.2f} ms)"
        )
        checks_passed += 1

        # 5. Cache hit increment on repeat /routes/search + /routes/simulate
        hits_before = client.get("/health").json()["cache"]["hits"]
        repeat_search = client.get(
            "/routes/search",
            params={
                "source": "NDLS",
                "dest": "BGP",
                "date": SMOKE_DATE,
                "travel_class": "3A",
                "season": "fog",
            },
        )
        assert repeat_search.status_code == 200
        repeat_sim = client.get("/routes/simulate", params=sim_params)
        assert repeat_sim.status_code == 200
        hits_after = client.get("/health").json()["cache"]["hits"]
        hit_delta = hits_after - hits_before
        assert hit_delta == 2, f"Expected cache hits to increment by 2, got {hit_delta}"
        print(f"[PASS] Cache hit check -> hits {hits_before} -> {hits_after} (+{hit_delta})")
        checks_passed += 1

        # 6. Unknown train_no returns clean 404
        missing_resp = client.get(
            "/routes/simulate",
            params={"train_no": "99999", "season": "fog", "layover_min": 60, "trials": 1000},
        )
        assert missing_resp.status_code == 404, (
            f"Expected 404 for unknown train_no, got {missing_resp.status_code}"
        )
        _assert_timing_header(missing_resp, "GET /routes/simulate (404)")
        assert "detail" in missing_resp.json()
        print("[PASS] GET /routes/simulate unknown train_no -> clean 404")
        checks_passed += 1

    print(f"\nSmoke check passed ({checks_passed} checks OK).")


if __name__ == "__main__":
    run_smoke_check()
