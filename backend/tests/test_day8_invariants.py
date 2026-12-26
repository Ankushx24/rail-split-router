"""Day 8 routing invariant & property tests across corridors, classes, and seasons."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.adapters.simulator import SimulatorAdapter
from app.engine.router import (
    NIGHT_END_MIN,
    NIGHT_START_MIN,
    SENIOR_MIN_INTERMEDIATE_HALT_MIN,
    SENIOR_MIN_LAYOVER_MIN,
    RoutingEngine,
)
from app.main import app, response_cache
from app.models import VALID_SEASONS, VALID_TRAVEL_CLASSES

CORRIDORS: tuple[tuple[str, str], ...] = (
    ("NDLS", "BGP"),
    ("NDLS", "HWH"),
    ("NDLS", "PNBE"),
    ("PNBE", "HWH"),
)
TRAVEL_DATES: tuple[date, ...] = (
    date(2026, 12, 8),   # mid-week normal demand (higher CNF rate)
    date(2026, 12, 25),  # Friday festival demand (more split-quota & RAC/WL)
)

_adapter = SimulatorAdapter()
_engine = RoutingEngine(_adapter)
client = TestClient(app)


def _hhmm_to_min(hhmm: str) -> int:
    hh, mm = map(int, hhmm.split(":"))
    return hh * 60 + mm


def _is_night(hhmm: str) -> bool:
    m = _hhmm_to_min(hhmm)
    return m >= NIGHT_START_MIN or m < NIGHT_END_MIN


@pytest.mark.parametrize(("source", "dest"), CORRIDORS)
@pytest.mark.parametrize("travel_class", VALID_TRAVEL_CLASSES)
@pytest.mark.parametrize("season", VALID_SEASONS)
def test_score_bounds_and_same_train_zero_miss_prob(
    source: str,
    dest: str,
    travel_class: str,
    season: str,
) -> None:
    resp = _engine.search(
        source=source,
        dest=dest,
        travel_date=date(2026, 12, 25),
        travel_class=travel_class,  # type: ignore[arg-type]
        season=season,  # type: ignore[arg-type]
        limit=50,
    )
    for opt in resp.results:
        assert 0.0 <= opt.score <= 100.0, (
            f"Score out of [0, 100] for {opt.journey_id}: {opt.score}"
        )
        if opt.strategy == "SPLIT_QUOTA_SAME_TRAIN":
            assert opt.same_train is True
            assert opt.delay_risk.risk_tier == "SAME_TRAIN"
            assert opt.delay_risk.miss_probability == 0.0, (
                f"Expected 0.0 miss prob for split-quota {opt.journey_id}, "
                f"got {opt.delay_risk.miss_probability}"
            )


@pytest.mark.parametrize(("source", "dest"), CORRIDORS)
@pytest.mark.parametrize("travel_class", VALID_TRAVEL_CLASSES)
@pytest.mark.parametrize("season", VALID_SEASONS)
def test_confirmed_only_never_returns_rac_or_wl(
    source: str,
    dest: str,
    travel_class: str,
    season: str,
) -> None:
    for travel_date in TRAVEL_DATES:
        resp = _engine.search(
            source=source,
            dest=dest,
            travel_date=travel_date,
            travel_class=travel_class,  # type: ignore[arg-type]
            season=season,  # type: ignore[arg-type]
            confirmed_only=True,
            limit=50,
        )
        for opt in resp.results:
            for leg in opt.legs:
                assert leg.availability.status == "CNF", (
                    f"confirmed_only=True leaked {leg.availability.status} leg in {opt.journey_id}"
                )


@pytest.mark.parametrize(("source", "dest"), CORRIDORS)
@pytest.mark.parametrize("travel_class", VALID_TRAVEL_CLASSES)
@pytest.mark.parametrize("season", VALID_SEASONS)
def test_senior_friendly_enforces_router_thresholds(
    source: str,
    dest: str,
    travel_class: str,
    season: str,
) -> None:
    resp = _engine.search(
        source=source,
        dest=dest,
        travel_date=date(2026, 12, 25),
        travel_class=travel_class,  # type: ignore[arg-type]
        season=season,  # type: ignore[arg-type]
        senior_friendly=True,
        limit=50,
    )
    for opt in resp.results:
        assert 0.0 <= opt.score <= 100.0
        if opt.strategy == "TRANSFER_1HOP":
            assert opt.layover_min is not None and opt.layover_min >= SENIOR_MIN_LAYOVER_MIN, (
                f"senior_friendly layover violation: {opt.layover_min} < {SENIOR_MIN_LAYOVER_MIN}"
            )
            assert opt.delay_risk.risk_tier != "HIGH", (
                f"senior_friendly leaked HIGH risk transfer: {opt.journey_id}"
            )
            leg1, leg2 = opt.legs
            t1 = _adapter.get_train(leg1.train_no)
            t2 = _adapter.get_train(leg2.train_no)
            assert t1 is not None and t2 is not None
            if t1.stops[-1].station_code != opt.hub_station:
                assert leg1.to_halt_min >= SENIOR_MIN_INTERMEDIATE_HALT_MIN, (
                    f"Short intermediate arrival halt {leg1.to_halt_min}m in {opt.journey_id}"
                )
            if t2.stops[0].station_code != opt.hub_station:
                assert leg2.from_halt_min >= SENIOR_MIN_INTERMEDIATE_HALT_MIN, (
                    f"Short intermediate departure halt {leg2.from_halt_min}m in {opt.journey_id}"
                )


@pytest.mark.parametrize(("source", "dest"), CORRIDORS)
@pytest.mark.parametrize("travel_class", VALID_TRAVEL_CLASSES)
@pytest.mark.parametrize("season", VALID_SEASONS)
def test_avoid_night_switch_excludes_night_transfer_window(
    source: str,
    dest: str,
    travel_class: str,
    season: str,
) -> None:
    resp = _engine.search(
        source=source,
        dest=dest,
        travel_date=date(2026, 12, 25),
        travel_class=travel_class,  # type: ignore[arg-type]
        season=season,  # type: ignore[arg-type]
        avoid_night_switch=True,
        limit=50,
    )
    for opt in resp.results:
        if opt.strategy == "TRANSFER_1HOP":
            assert opt.is_night_switch is False
            leg1, leg2 = opt.legs
            assert not _is_night(leg1.arrival_time), (
                f"Night hub arrival {leg1.arrival_time} leaked in {opt.journey_id}"
            )
            assert not _is_night(leg2.departure_time), (
                f"Night hub departure {leg2.departure_time} leaked in {opt.journey_id}"
            )


@pytest.mark.parametrize(("source", "dest"), CORRIDORS)
@pytest.mark.parametrize("season", VALID_SEASONS)
def test_repeated_queries_are_deterministic(source: str, dest: str, season: str) -> None:
    run1 = _engine.search(
        source=source,
        dest=dest,
        travel_date=date(2026, 12, 25),
        travel_class="3A",
        season=season,  # type: ignore[arg-type]
        limit=50,
    )
    run2 = _engine.search(
        source=source,
        dest=dest,
        travel_date=date(2026, 12, 25),
        travel_class="3A",
        season=season,  # type: ignore[arg-type]
        limit=50,
    )
    assert [(o.journey_id, o.score) for o in run1.results] == [
        (o.journey_id, o.score) for o in run2.results
    ]


def test_api_determinism_without_cache() -> None:
    response_cache.clear()
    params = {
        "source": "NDLS",
        "dest": "BGP",
        "date": "2026-12-25",
        "travel_class": "3A",
        "season": "fog",
        "limit": 25,
    }
    r1 = client.get("/routes/search", params=params)
    assert r1.status_code == 200
    response_cache.clear()
    r2 = client.get("/routes/search", params=params)
    assert r2.status_code == 200

    seq1 = [(o["journey_id"], o["score"]) for o in r1.json()["results"]]
    seq2 = [(o["journey_id"], o["score"]) for o in r2.json()["results"]]
    assert seq1 == seq2
