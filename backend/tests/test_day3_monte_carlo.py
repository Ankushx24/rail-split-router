"""Day 3 tests for Monte Carlo delay simulator, /routes/simulate, and /corridor/overview."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.engine.monte_carlo import DEFAULT_LAYOVER_SWEEP, simulate_transfer_delay
from app.main import app

client = TestClient(app)


def test_monte_carlo_determinism() -> None:
    res1 = simulate_transfer_delay(median_min=45, p90_min=120, layover_min=60, trials=2000, seed=42, season="fog")
    res2 = simulate_transfer_delay(median_min=45, p90_min=120, layover_min=60, trials=2000, seed=42, season="fog")
    assert res1 == res2

    res_diff_seed = simulate_transfer_delay(
        median_min=45, p90_min=120, layover_min=60, trials=2000, seed=99, season="fog"
    )
    assert res1.max_sample_min != res_diff_seed.max_sample_min or res1.histogram != res_diff_seed.histogram


def test_monte_carlo_convergence_vs_analytical() -> None:
    res = simulate_transfer_delay(
        median_min=35,
        p90_min=95,
        layover_min=60,
        trials=4000,
        seed=42,
        season="fog",
    )
    assert res.abs_diff <= 0.03
    assert res.abs_diff == pytest.approx(
        abs(res.simulated_miss_prob - res.analytical_miss_prob), abs=1e-4
    )
    assert res.p50_min <= res.p75_min <= res.p90_min <= res.p95_min <= res.max_sample_min
    assert res.p50_min == pytest.approx(35.0, rel=0.08)
    assert res.p90_min == pytest.approx(95.0, rel=0.08)


def test_monte_carlo_sensitivity_curve_monotonic_non_increasing() -> None:
    res = simulate_transfer_delay(
        median_min=55,
        p90_min=150,
        layover_min=60,
        trials=3000,
        seed=123,
        season="fog",
    )
    sweep_values = [pt.layover_min for pt in res.layover_sensitivity]
    assert sweep_values == list(DEFAULT_LAYOVER_SWEEP)

    analytical_probs = [pt.analytical_miss_prob for pt in res.layover_sensitivity]
    simulated_probs = [pt.simulated_miss_prob for pt in res.layover_sensitivity]
    for prev, curr in zip(analytical_probs, analytical_probs[1:]):
        assert curr <= prev
    for prev, curr in zip(simulated_probs, simulated_probs[1:]):
        assert curr <= prev


def test_monte_carlo_histogram_sums_and_cumulative_pct() -> None:
    trials = 2500
    res = simulate_transfer_delay(
        median_min=40,
        p90_min=135,
        layover_min=75,
        trials=trials,
        seed=7,
        season="normal",
    )
    assert len(res.histogram) == 13  # 12 buckets (0-15..165-180) + 180+
    assert res.histogram[0].start_min == 0
    assert res.histogram[0].end_min == 15
    assert res.histogram[-1].label == "180+"
    assert res.histogram[-1].end_min is None

    total_count = sum(b.count for b in res.histogram)
    assert total_count == trials
    assert res.histogram[-1].cumulative_pct >= 99.9

    prev_cum = 0.0
    for b in res.histogram:
        assert b.cumulative_pct >= prev_cum
        prev_cum = b.cumulative_pct


def test_monte_carlo_degenerate_inputs() -> None:
    zero_both = simulate_transfer_delay(0, 0, layover_min=30, trials=500, seed=42)
    assert zero_both.simulated_miss_prob == 0.0
    assert zero_both.analytical_miss_prob == 0.0
    assert zero_both.max_sample_min == 0.0
    assert sum(b.count for b in zero_both.histogram) == 500

    zero_med = simulate_transfer_delay(0, 40, layover_min=40, trials=2000, seed=42)
    assert zero_med.abs_diff <= 0.03

    flat = simulate_transfer_delay(30, 30, layover_min=20, trials=500, seed=42)
    assert flat.simulated_miss_prob == 1.0
    assert flat.analytical_miss_prob == 1.0
    assert flat.p50_min == 30.0
    assert flat.p95_min == 30.0

    flat_above = simulate_transfer_delay(30, 30, layover_min=45, trials=500, seed=42)
    assert flat_above.simulated_miss_prob == 0.0
    assert flat_above.analytical_miss_prob == 0.0


def test_routes_simulate_endpoint_200_and_cors() -> None:
    resp = client.get(
        "/routes/simulate",
        params={
            "train_no": "12310",
            "season": "fog",
            "layover_min": 60,
            "trials": 2000,
            "seed": 42,
        },
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

    body = resp.json()
    assert body["train_no"] == "12310"
    assert body["season"] == "fog"
    assert body["layover_min"] == 60
    assert body["trials"] == 2000
    assert body["seed"] == 42
    assert body["data_source"] == "simulated_corridor_seed"
    assert body["abs_diff"] <= 0.04
    assert sum(b["count"] for b in body["histogram"]) == 2000
    assert len(body["layover_sensitivity"]) == len(DEFAULT_LAYOVER_SWEEP)
    assert body["risk_tier"] in {"LOW", "MEDIUM", "HIGH"}


@pytest.mark.parametrize(
    ("params", "expected_status"),
    [
        ({"train_no": "99999", "layover_min": 60, "trials": 2000}, 404),
        ({"train_no": "12310", "layover_min": 0, "trials": 2000}, 400),
        ({"train_no": "12310", "layover_min": 721, "trials": 2000}, 400),
        ({"train_no": "12310", "layover_min": 60, "trials": 499}, 400),
        ({"train_no": "12310", "layover_min": 60, "trials": 10001}, 400),
        ({"train_no": "12310", "layover_min": 60, "trials": 2000, "season": "monsoon"}, 400),
    ],
)
def test_routes_simulate_error_cases(params: dict[str, str | int], expected_status: int) -> None:
    resp = client.get("/routes/simulate", params=params)
    assert resp.status_code == expected_status


def test_corridor_overview_endpoint() -> None:
    resp = client.get(
        "/corridor/overview",
        headers={"Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    body = resp.json()
    assert body["active_adapter"] == "simulator"
    assert body["data_source"] == "simulated_corridor_seed"
    assert "simulated" in body["disclaimer"].lower()
    assert 20 <= body["station_count"] <= 25
    assert 30 <= body["train_count"] <= 35
    assert body["overnight_train_count"] >= 5
    assert "mainline" in body["branch_counts"]
    assert "loop" in body["branch_counts"]
    assert len(body["route_variants"]) >= 3
    assert len(body["demo_corridors"]) == 4
    pairs = {(c["source"], c["dest"]) for c in body["demo_corridors"]}
    assert pairs == {("NDLS", "BGP"), ("NDLS", "HWH"), ("NDLS", "PNBE"), ("PNBE", "HWH")}
