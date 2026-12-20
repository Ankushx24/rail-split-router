"""Day 2 tests for analytical delay-risk scoring, routing engine, and /routes/search API."""

from __future__ import annotations

import math
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.adapters.simulator import SimulatorAdapter
from app.engine.delay_risk import Z_90, assess_delay_risk, same_train_delay_risk
from app.engine.router import RoutingEngine
from app.main import app
from app.utils import estimate_telescopic_fare

client = TestClient(app)


def test_delay_risk_log_normal_formula_and_tiers() -> None:
    # Verify exact analytical fit: at layover == median, P(delay > layover) == 0.50;
    # at layover == p90, P(delay > layover) == 0.10.
    med, p90 = 25, 68
    at_med = assess_delay_risk(med, p90, layover_min=med, season="normal")
    assert at_med.miss_probability == pytest.approx(0.5, abs=0.001)
    assert at_med.risk_tier == "HIGH"

    at_p90 = assess_delay_risk(med, p90, layover_min=p90, season="fog")
    assert at_p90.miss_probability == pytest.approx(0.1, abs=0.001)
    assert at_p90.effective_buffer_min == 0

    safe = assess_delay_risk(med, p90, layover_min=75, season="fog")
    assert safe.risk_tier == "LOW"
    assert safe.effective_buffer_min == 7
    assert "75m" in safe.risk_reason
    assert "68m" in safe.risk_reason
    assert "+7m buffer" in safe.risk_reason

    # Verify parameter consistency with Z_90.
    mu = math.log(med)
    sigma = (math.log(p90) - mu) / Z_90
    z = (math.log(75) - mu) / sigma
    expected = round(1.0 - 0.5 * (1.0 + math.erf(z / math.sqrt(2.0))), 4)
    assert safe.miss_probability == expected

    # Medium risk band [0.10, 0.30).
    medium = assess_delay_risk(med, p90, layover_min=45, season="normal")
    assert 0.10 <= medium.miss_probability < 0.30
    assert medium.risk_tier == "MEDIUM"


def test_delay_risk_monotonicity_and_fog_vs_normal() -> None:
    layovers = [15, 30, 45, 60, 90, 120, 180, 240]
    normal_probs = [assess_delay_risk(20, 55, lay, "normal").miss_probability for lay in layovers]
    fog_probs = [assess_delay_risk(70, 190, lay, "fog").miss_probability for lay in layovers]

    # Larger layover must never increase miss probability.
    for prev, curr in zip(normal_probs, normal_probs[1:]):
        assert curr <= prev
    for prev, curr in zip(fog_probs, fog_probs[1:]):
        assert curr <= prev

    # Fog delays must yield >= normal miss probability at every layover.
    for n_p, f_p in zip(normal_probs, fog_probs):
        assert f_p >= n_p


def test_delay_risk_degenerate_edge_cases() -> None:
    zero_lay = assess_delay_risk(20, 60, layover_min=0, season="normal")
    assert zero_lay.miss_probability == 1.0
    assert zero_lay.risk_tier == "HIGH"

    neg_lay = assess_delay_risk(20, 60, layover_min=-15, season="fog")
    assert neg_lay.miss_probability == 1.0
    assert neg_lay.risk_tier == "HIGH"

    zero_both = assess_delay_risk(0, 0, layover_min=45, season="normal")
    assert zero_both.miss_probability == 0.0
    assert zero_both.risk_tier == "LOW"

    zero_med = assess_delay_risk(0, 40, layover_min=40, season="normal")
    assert zero_med.miss_probability == pytest.approx(0.10, abs=0.002)
    zero_med_later = assess_delay_risk(0, 40, layover_min=80, season="normal")
    assert zero_med_later.miss_probability <= zero_med.miss_probability

    neg_med = assess_delay_risk(-5, 30, layover_min=45, season="normal")
    assert 0.0 <= neg_med.miss_probability <= 1.0

    flat_lt = assess_delay_risk(30, 30, layover_min=20, season="normal")
    flat_eq = assess_delay_risk(30, 30, layover_min=30, season="normal")
    flat_gt = assess_delay_risk(30, 30, layover_min=40, season="normal")
    assert flat_lt.miss_probability == 1.0
    assert flat_eq.miss_probability == 0.5
    assert flat_gt.miss_probability == 0.0

    inv_p90 = assess_delay_risk(40, 20, layover_min=50, season="normal")
    assert inv_p90.miss_probability == 0.0

    same = same_train_delay_risk("fog")
    assert same.risk_tier == "SAME_TRAIN"
    assert same.miss_probability == 0.0


def test_split_quota_midnight_rollover_date_math() -> None:
    adapter = SimulatorAdapter()
    engine = RoutingEngine(adapter)
    travel_date = date(2026, 12, 25)
    resp = engine.search("NDLS", "BGP", travel_date, travel_class="3A", limit=50)

    splits = [o for o in resp.results if o.strategy == "SPLIT_QUOTA_SAME_TRAIN"]
    assert splits, "Expected split-quota candidates for NDLS -> BGP on 2026-12-25"

    saw_next_day_pivot = False
    for opt in splits:
        assert opt.same_train is True
        assert opt.delay_risk.risk_tier == "SAME_TRAIN"
        assert opt.delay_risk.miss_probability == 0.0
        assert len(opt.legs) == 2
        leg1, leg2 = opt.legs
        assert leg1.train_no == leg2.train_no
        assert leg1.to_code == leg2.from_code == opt.hub_station
        assert leg1.travel_date == travel_date.isoformat()

        train = adapter.get_train(leg1.train_no)
        assert train is not None
        stops_map = {s.station_code: s for s in train.stops}
        expected_delta = stops_map[leg2.from_code].day_offset - stops_map[leg1.from_code].day_offset
        expected_leg2_date = (travel_date + timedelta(days=expected_delta)).isoformat()
        assert leg2.travel_date == expected_leg2_date
        if expected_delta > 0:
            saw_next_day_pivot = True

        # Verify exact fare sum and transparent direct fare diff against the same train's direct fare.
        assert opt.total_fare_inr == leg1.fare_inr + leg2.fare_inr
        direct_dist = stops_map["BGP"].distance_km - stops_map["NDLS"].distance_km
        direct_fare = estimate_telescopic_fare(direct_dist, "3A", train.train_type)
        assert opt.direct_fare_diff_inr == opt.total_fare_inr - direct_fare

    assert saw_next_day_pivot, "Expected at least one overnight pivot crossing midnight"


@pytest.mark.parametrize(("source", "dest"), [("NDLS", "BGP"), ("NDLS", "HWH")])
def test_routes_search_endpoint_valid_journeys_and_invariants(source: str, dest: str) -> None:
    resp = client.get(
        "/routes/search",
        params={
            "source": source,
            "dest": dest,
            "date": "2026-12-25",
            "travel_class": "3A",
            "season": "normal",
            "limit": 50,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == len(body["results"])
    assert body["count"] >= 3
    assert body["data_source"] == "simulated_corridor_seed"
    assert sum(body["strategy_counts"].values()) == body["count"]

    direct_resp = client.get(
        "/routes/direct",
        params={"source": source, "dest": dest, "date": "2026-12-25", "travel_class": "3A"},
    )
    assert direct_resp.status_code == 200
    direct_fares = {r["train_no"]: r["estimated_fare_inr"] for r in direct_resp.json()["results"]}

    for opt in body["results"]:
        assert 0.0 <= opt["score"] <= 100.0
        bd = opt["score_breakdown"]
        expected_score = round(
            min(
                100.0,
                max(
                    0.0,
                    bd["availability_score"]
                    + bd["duration_score"]
                    + bd["fare_score"]
                    + bd["reliability_score"]
                    + bd["transfer_penalty"],
                ),
            ),
            2,
        )
        assert opt["score"] == expected_score
        assert opt["total_fare_inr"] == sum(leg["fare_inr"] for leg in opt["legs"])
        assert opt["total_distance_km"] == sum(leg["distance_km"] for leg in opt["legs"])

        if opt["strategy"] == "DIRECT":
            train_no = opt["legs"][0]["train_no"]
            assert opt["total_fare_inr"] == direct_fares[train_no]
            assert opt["direct_fare_diff_inr"] == 0
            assert opt["same_train"] is True
        elif opt["strategy"] == "SPLIT_QUOTA_SAME_TRAIN":
            train_no = opt["legs"][0]["train_no"]
            assert opt["direct_fare_diff_inr"] == opt["total_fare_inr"] - direct_fares[train_no]
            assert opt["delay_risk"]["risk_tier"] == "SAME_TRAIN"
            assert opt["delay_risk"]["miss_probability"] == 0.0
        else:
            assert opt["strategy"] == "TRANSFER_1HOP"
            assert opt["same_train"] is False
            assert opt["legs"][0]["train_no"] != opt["legs"][1]["train_no"]
            assert 30 <= opt["layover_min"] <= 360


def test_avoid_night_switch_filter_and_counts() -> None:
    base = client.get(
        "/routes/search",
        params={"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "travel_class": "3A", "limit": 50},
    ).json()
    assert any(o["strategy"] == "TRANSFER_1HOP" and o["is_night_switch"] for o in base["results"])

    filtered = client.get(
        "/routes/search",
        params={
            "source": "NDLS",
            "dest": "BGP",
            "date": "2026-12-25",
            "travel_class": "3A",
            "avoid_night_switch": "true",
            "limit": 50,
        },
    ).json()
    assert filtered["filtered_out_counts"]["avoid_night_switch"] > 0

    for opt in filtered["results"]:
        if opt["strategy"] == "TRANSFER_1HOP":
            assert opt["is_night_switch"] is False
            arr_hh, arr_mm = map(int, opt["legs"][0]["arrival_time"].split(":"))
            dep_hh, dep_mm = map(int, opt["legs"][1]["departure_time"].split(":"))
            arr_min = arr_hh * 60 + arr_mm
            dep_min = dep_hh * 60 + dep_mm
            assert 300 <= arr_min < 1380
            assert 300 <= dep_min < 1380

    # Same-train split-quota options must NOT be dropped by avoid_night_switch.
    base_splits = {o["journey_id"] for o in base["results"] if o["strategy"] == "SPLIT_QUOTA_SAME_TRAIN"}
    filt_splits = {o["journey_id"] for o in filtered["results"] if o["strategy"] == "SPLIT_QUOTA_SAME_TRAIN"}
    assert base_splits == filt_splits


def test_senior_friendly_and_confirmed_only_filters() -> None:
    senior = client.get(
        "/routes/search",
        params={
            "source": "NDLS",
            "dest": "BGP",
            "date": "2026-12-25",
            "travel_class": "3A",
            "season": "fog",
            "senior_friendly": "true",
            "limit": 50,
        },
    ).json()
    assert senior["filtered_out_counts"]["senior_friendly"] > 0

    adapter = SimulatorAdapter()
    for opt in senior["results"]:
        if opt["strategy"] == "TRANSFER_1HOP":
            assert opt["layover_min"] >= 60
            assert opt["delay_risk"]["risk_tier"] != "HIGH"
            leg1, leg2 = opt["legs"]
            train1 = adapter.get_train(leg1["train_no"])
            train2 = adapter.get_train(leg2["train_no"])
            assert train1 is not None and train2 is not None
            if train1.stops[-1].station_code != opt["hub_station"]:
                assert leg1["to_halt_min"] >= 5
            if train2.stops[0].station_code != opt["hub_station"]:
                assert leg2["from_halt_min"] >= 5

    # confirmed_only on a less congested mid-week date yields CNF legs across the board.
    confirmed = client.get(
        "/routes/search",
        params={
            "source": "NDLS",
            "dest": "BGP",
            "date": "2026-12-08",
            "travel_class": "3A",
            "confirmed_only": "true",
            "limit": 50,
        },
    ).json()
    assert confirmed["count"] > 0
    assert confirmed["filtered_out_counts"]["confirmed_only"] > 0
    for opt in confirmed["results"]:
        assert all(leg["availability"]["status"] == "CNF" for leg in opt["legs"])


def test_fog_season_increases_or_equals_normal_miss_prob_for_same_transfers() -> None:
    normal_resp = client.get(
        "/routes/search",
        params={
            "source": "NDLS",
            "dest": "BGP",
            "date": "2026-12-25",
            "travel_class": "3A",
            "season": "normal",
            "limit": 50,
        },
    ).json()
    fog_resp = client.get(
        "/routes/search",
        params={
            "source": "NDLS",
            "dest": "BGP",
            "date": "2026-12-25",
            "travel_class": "3A",
            "season": "fog",
            "limit": 50,
        },
    ).json()

    normal_map = {
        o["journey_id"]: o["delay_risk"]["miss_probability"]
        for o in normal_resp["results"]
        if o["strategy"] == "TRANSFER_1HOP"
    }
    fog_map = {
        o["journey_id"]: o["delay_risk"]["miss_probability"]
        for o in fog_resp["results"]
        if o["strategy"] == "TRANSFER_1HOP"
    }
    shared = set(normal_map) & set(fog_map)
    assert len(shared) >= 5
    for jid in shared:
        assert fog_map[jid] >= normal_map[jid]


def test_sort_modes() -> None:
    fastest = client.get(
        "/routes/search",
        params={"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "sort_by": "fastest", "limit": 20},
    ).json()["results"]
    durations = [o["total_duration_min"] for o in fastest]
    assert durations == sorted(durations)

    cheapest = client.get(
        "/routes/search",
        params={"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "sort_by": "cheapest", "limit": 20},
    ).json()["results"]
    fares = [o["total_fare_inr"] for o in cheapest]
    assert fares == sorted(fares)

    safest = client.get(
        "/routes/search",
        params={"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "season": "fog", "sort_by": "safest", "limit": 20},
    ).json()["results"]
    probs = [o["delay_risk"]["miss_probability"] for o in safest]
    assert probs == sorted(probs)


@pytest.mark.parametrize(
    ("params", "expected_status"),
    [
        ({"source": "XXXX", "dest": "BGP", "date": "2026-12-25"}, 404),
        ({"source": "NDLS", "dest": "YYYY", "date": "2026-12-25"}, 404),
        ({"source": "NDLS", "dest": "NDLS", "date": "2026-12-25"}, 400),
        ({"source": "NDLS", "dest": "BGP", "date": "25-12-2026"}, 400),
        ({"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "travel_class": "1A"}, 400),
        ({"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "season": "monsoon"}, 400),
        ({"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "sort_by": "random"}, 400),
        (
            {
                "source": "NDLS",
                "dest": "BGP",
                "date": "2026-12-25",
                "min_layover_min": 180,
                "max_layover_min": 120,
            },
            400,
        ),
    ],
)
def test_routes_search_invalid_params(params: dict[str, str | int], expected_status: int) -> None:
    resp = client.get("/routes/search", params=params)
    assert resp.status_code == expected_status
