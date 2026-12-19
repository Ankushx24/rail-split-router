"""Day 1 validation tests for corridor seed data, SimulatorAdapter, and FastAPI endpoints."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.adapters.simulator import SimulatorAdapter
from app.main import app

SEED_PATH = BACKEND_DIR / "data" / "corridor_seed.json"
client = TestClient(app)


@pytest.fixture(scope="module")
def seed_data() -> dict:
    assert SEED_PATH.exists(), f"Seed file missing: {SEED_PATH}"
    with SEED_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def test_seed_metadata_and_counts(seed_data: dict) -> None:
    assert seed_data["data_source"] == "simulated_corridor_seed"
    assert "simulated" in seed_data["disclaimer"].lower()
    assert 20 <= len(seed_data["stations"]) <= 25
    assert 30 <= len(seed_data["trains"]) <= 35

    station_codes = [s["code"] for s in seed_data["stations"]]
    assert len(station_codes) == len(set(station_codes)), "Duplicate station codes"

    train_nos = [t["train_no"] for t in seed_data["trains"]]
    assert len(train_nos) == len(set(train_nos)), "Duplicate train numbers"


def test_every_stop_references_valid_station_and_monotonic_schedule(seed_data: dict) -> None:
    valid_codes = {s["code"] for s in seed_data["stations"]}
    valid_classes = {"SL", "3A", "2A", "CC"}
    valid_days = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}
    overnight_trains = 0

    for train in seed_data["trains"]:
        assert set(train["classes"]).issubset(valid_classes)
        assert set(train["days_of_run"]).issubset(valid_days)
        stops = train["stops"]
        assert len(stops) >= 2

        if stops[-1]["day_offset"] > stops[0]["day_offset"]:
            overnight_trains += 1

        # Validate delay profiles
        for season in ("normal", "fog"):
            metrics = train["delay_profile"][season]
            assert 0 <= metrics["median_min"] <= metrics["p90_min"]

        prev_dep_abs = -1
        prev_dist = -1
        for idx, stop in enumerate(stops):
            assert stop["station_code"] in valid_codes, (
                f"Invalid station {stop['station_code']} in train {train['train_no']}"
            )
            assert 0 <= stop["arrival_min"] < 1440
            assert 0 <= stop["departure_min"] < 1440
            assert stop["day_offset"] >= 0
            assert stop["halt_min"] >= 0

            arr_abs = stop["day_offset"] * 1440 + stop["arrival_min"]
            dep_abs = stop["day_offset"] * 1440 + stop["departure_min"]
            assert dep_abs - arr_abs == stop["halt_min"], (
                f"Halt mismatch on {train['train_no']} at {stop['station_code']}"
            )

            if idx == 0:
                assert stop["distance_km"] == 0
                assert stop["halt_min"] == 0
            else:
                assert stop["distance_km"] > prev_dist, (
                    f"Non-increasing distance on {train['train_no']} at {stop['station_code']}"
                )
                assert arr_abs > prev_dep_abs, (
                    f"Non-chronological stop on {train['train_no']} at {stop['station_code']}"
                )

            if idx == len(stops) - 1:
                assert stop["halt_min"] == 0

            prev_dep_abs = dep_abs
            prev_dist = stop["distance_km"]

    assert overnight_trains >= 5, "Expected multiple overnight trains crossing midnight"


def test_simulator_availability_is_deterministic_and_quota_aware() -> None:
    adapter = SimulatorAdapter(seed_path=SEED_PATH, seed_state=42)
    d = date(2026, 12, 25)  # Friday + festival rush window

    snap1 = adapter.get_availability("12302", "NDLS", "PNBE", "3A", d)
    snap2 = adapter.get_availability("12302", "NDLS", "PNBE", "3A", d)
    assert snap1 == snap2
    assert snap1.quota == "GNWL"
    assert snap1.rush_factor == "festival"
    assert snap1.simulated is True

    pqwl_snap = adapter.get_availability("12302", "CNB", "PNBE", "3A", d)
    assert pqwl_snap.quota == "PQWL"

    fog = adapter.get_delay_profile("12302", "fog")
    normal = adapter.get_delay_profile("12302", "normal")
    assert fog.median_min > normal.median_min


def test_health_endpoint() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["active_adapter"] == "simulator"
    assert body["data_source"] == "simulated_corridor_seed"
    assert 20 <= body["station_count"] <= 25
    assert 30 <= body["train_count"] <= 35
    assert body["disclaimer"]


def test_stations_endpoint_and_search() -> None:
    all_resp = client.get("/stations")
    assert all_resp.status_code == 200
    assert len(all_resp.json()) >= 20

    search_resp = client.get("/stations", params={"q": "bhagalpur"})
    assert search_resp.status_code == 200
    matches = search_resp.json()
    assert any(s["code"] == "BGP" for s in matches)


def test_trains_and_train_detail_endpoints() -> None:
    list_resp = client.get("/trains", params={"train_type": "Rajdhani"})
    assert list_resp.status_code == 200
    trains = list_resp.json()
    assert len(trains) >= 2
    assert all(t["train_type"] == "Rajdhani" for t in trains)

    detail_resp = client.get("/trains/12310")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["train_no"] == "12310"
    assert detail["stops"][0]["station_code"] == "NDLS"
    assert detail["stops"][-1]["station_code"] == "PNBE"
    assert "fog" in detail["delay_profile"]

    missing_resp = client.get("/trains/99999")
    assert missing_resp.status_code == 404


def test_direct_routes_endpoint_and_midnight_rollover() -> None:
    resp = client.get(
        "/routes/direct",
        params={
            "source": "NDLS",
            "dest": "PNBE",
            "date": "2026-12-25",
            "travel_class": "3A",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == len(body["results"])
    assert body["count"] >= 5

    # Verify overnight rollover produces positive realistic durations and fares.
    saw_overnight = False
    for item in body["results"]:
        assert item["source"] == "NDLS"
        assert item["dest"] == "PNBE"
        assert item["travel_class"] == "3A"
        assert item["distance_km"] == 998
        assert item["duration_min"] >= 540
        assert item["estimated_fare_inr"] > 0
        assert item["availability"]["status"] in {"CNF", "RAC", "WL"}
        assert item["availability"]["quota"] in {"GNWL", "PQWL"}
        if item["arrival_day_offset"] > item["departure_day_offset"]:
            saw_overnight = True
    assert saw_overnight, "Expected overnight NDLS->PNBE trains"

    # Loop branch direct query check
    loop_resp = client.get(
        "/routes/direct",
        params={
            "source": "PNBE",
            "dest": "BGP",
            "date": "2026-12-25",
            "travel_class": "3A",
        },
    )
    assert loop_resp.status_code == 200
    assert loop_resp.json()["count"] >= 2


@pytest.mark.parametrize(
    ("params", "expected_status"),
    [
        ({"source": "XXXX", "dest": "PNBE", "date": "2026-12-25", "travel_class": "3A"}, 404),
        ({"source": "NDLS", "dest": "YYYY", "date": "2026-12-25", "travel_class": "3A"}, 404),
        ({"source": "NDLS", "dest": "NDLS", "date": "2026-12-25", "travel_class": "3A"}, 400),
        ({"source": "NDLS", "dest": "PNBE", "date": "25-12-2026", "travel_class": "3A"}, 400),
        ({"source": "NDLS", "dest": "PNBE", "date": "2026-12-25", "travel_class": "1A"}, 400),
    ],
)
def test_direct_routes_edge_cases(params: dict[str, str], expected_status: int) -> None:
    resp = client.get("/routes/direct", params=params)
    assert resp.status_code == expected_status
