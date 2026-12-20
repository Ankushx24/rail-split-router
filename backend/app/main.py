"""FastAPI entrypoint for the Train Split-Quota & Delay-Aware Routing Engine."""

from __future__ import annotations

import os
from datetime import date

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.base import DataSource
from app.adapters.simulator import SimulatorAdapter
from app.engine.router import RoutingEngine
from app.models import (
    VALID_SEASONS,
    VALID_SORT_BY,
    VALID_TRAVEL_CLASSES,
    CorridorSummary,
    DirectRouteResponse,
    RouteSearchResponse,
    Station,
    Train,
    TrainSummary,
    TravelClass,
)


def create_adapter() -> DataSource:
    adapter_name = os.getenv("DATA_ADAPTER", "simulator").strip().lower()
    if adapter_name == "simulator":
        seed_state = int(os.getenv("SEED_RANDOM_STATE", "42"))
        return SimulatorAdapter(seed_state=seed_state)
    raise ValueError(
        f"Unsupported DATA_ADAPTER='{adapter_name}'. Supported adapters: 'simulator'."
    )


adapter: DataSource = create_adapter()
router_engine = RoutingEngine(adapter)

app = FastAPI(
    title="Train Split-Quota & Delay-Aware Routing Engine",
    version="0.2.0",
    description=(
        "Day 2 API exposing a pluggable DataSource adapter layer, analytical log-normal "
        "delay-risk scoring, same-train split-quota stitching, and 1-hop time-expanded routing "
        "over a simulated Delhi–Patna–Howrah mainline & Bhagalpur loop corridor dataset."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=CorridorSummary, tags=["System"])
def health_check() -> CorridorSummary:
    return CorridorSummary(
        status="ok",
        active_adapter=adapter.name,
        data_source=adapter.data_source,
        station_count=len(adapter.get_stations()),
        train_count=len(adapter.get_trains()),
        disclaimer=adapter.disclaimer,
    )


@app.get("/stations", response_model=list[Station], tags=["Corridor"])
def list_stations(
    q: str | None = Query(default=None, description="Filter by station code or name"),
) -> list[Station]:
    stations = adapter.get_stations()
    if not q:
        return stations
    needle = q.strip().lower()
    return [
        s
        for s in stations
        if needle in s.code.lower() or needle in s.name.lower()
    ]


@app.get("/trains", response_model=list[TrainSummary], tags=["Corridor"])
def list_trains(
    train_type: str | None = Query(default=None, description="Filter by train type"),
) -> list[TrainSummary]:
    trains = adapter.get_trains()
    if train_type:
        needle = train_type.strip().lower()
        trains = [t for t in trains if needle in t.train_type.lower()]

    return [
        TrainSummary(
            train_no=t.train_no,
            name=t.name,
            train_type=t.train_type,
            origin=t.stops[0].station_code,
            destination=t.stops[-1].station_code,
            days_of_run=t.days_of_run,
            classes=t.classes,
            stops_count=len(t.stops),
            total_distance_km=t.stops[-1].distance_km,
            delay_profile=t.delay_profile,
        )
        for t in trains
    ]


@app.get("/trains/{train_no}", response_model=Train, tags=["Corridor"])
def get_train(train_no: str) -> Train:
    train = adapter.get_train(train_no)
    if train is None:
        raise HTTPException(status_code=404, detail=f"Train '{train_no}' not found.")
    return train


def _validate_route_basics(
    source: str,
    dest: str,
    travel_date_str: str,
    travel_class: str,
) -> tuple[str, str, date, TravelClass]:
    src = source.strip().upper()
    dst = dest.strip().upper()
    cls_upper = travel_class.strip().upper()

    if cls_upper not in VALID_TRAVEL_CLASSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid travel_class '{travel_class}'. Allowed values: {', '.join(VALID_TRAVEL_CLASSES)}.",
        )

    try:
        parsed_date = date.fromisoformat(travel_date_str.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid date '{travel_date_str}'. Expected YYYY-MM-DD.",
        ) from exc

    station_codes = {s.code for s in adapter.get_stations()}
    if src not in station_codes:
        raise HTTPException(status_code=404, detail=f"Unknown source station '{src}'.")
    if dst not in station_codes:
        raise HTTPException(status_code=404, detail=f"Unknown destination station '{dst}'.")
    if src == dst:
        raise HTTPException(
            status_code=400,
            detail="Source and destination stations must be different.",
        )

    return src, dst, parsed_date, cls_upper  # type: ignore[return-value]


@app.get("/routes/direct", response_model=DirectRouteResponse, tags=["Routing"])
def search_direct_routes(
    source: str = Query(..., description="Origin station code (e.g., NDLS)"),
    dest: str = Query(..., description="Destination station code (e.g., PNBE)"),
    travel_date_str: str = Query(..., alias="date", description="Journey date (YYYY-MM-DD)"),
    travel_class: str = Query(default="3A", description="Travel class: SL, 3A, 2A, or CC"),
) -> DirectRouteResponse:
    src, dst, parsed_date, cls_upper = _validate_route_basics(
        source, dest, travel_date_str, travel_class
    )
    results = adapter.find_direct_trains(src, dst, parsed_date, cls_upper)
    return DirectRouteResponse(
        source=src,
        dest=dst,
        date=parsed_date.isoformat(),
        travel_class=cls_upper,
        count=len(results),
        data_source=adapter.data_source,
        disclaimer=adapter.disclaimer,
        results=results,
    )


@app.get("/routes/search", response_model=RouteSearchResponse, tags=["Routing"])
def search_routes(
    source: str = Query(..., description="Origin station code (e.g., NDLS)"),
    dest: str = Query(..., description="Destination station code (e.g., BGP)"),
    travel_date_str: str = Query(..., alias="date", description="Journey date (YYYY-MM-DD)"),
    travel_class: str = Query(default="3A", description="Travel class: SL, 3A, 2A, or CC"),
    season: str = Query(default="normal", description="Delay profile season: normal or fog"),
    min_layover_min: int = Query(default=30, ge=10, le=240, description="Minimum layover in minutes"),
    max_layover_min: int = Query(default=360, ge=60, le=1440, description="Maximum layover in minutes"),
    avoid_night_switch: bool = Query(
        default=False,
        description="Exclude 1-hop transfers where hub arrival or leg 2 departure is in [23:00, 05:00)",
    ),
    senior_friendly: bool = Query(
        default=False,
        description="Exclude 1-hop transfers with layover < 60m, short intermediate hub halt < 5m, or HIGH risk",
    ),
    confirmed_only: bool = Query(
        default=False,
        description="Keep only journeys where every leg has status CNF",
    ),
    sort_by: str = Query(
        default="recommended",
        description="Sort order: recommended, fastest, cheapest, or safest",
    ),
    limit: int = Query(default=15, ge=1, le=50, description="Maximum number of results to return"),
) -> RouteSearchResponse:
    src, dst, parsed_date, cls_upper = _validate_route_basics(
        source, dest, travel_date_str, travel_class
    )

    season_key = season.strip().lower()
    if season_key not in VALID_SEASONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid season '{season}'. Allowed values: {', '.join(VALID_SEASONS)}.",
        )

    sort_key = sort_by.strip().lower()
    if sort_key not in VALID_SORT_BY:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid sort_by '{sort_by}'. Allowed values: {', '.join(VALID_SORT_BY)}.",
        )

    if min_layover_min > max_layover_min:
        raise HTTPException(
            status_code=400,
            detail="min_layover_min cannot be greater than max_layover_min.",
        )

    return router_engine.search(
        source=src,
        dest=dst,
        travel_date=parsed_date,
        travel_class=cls_upper,
        season=season_key,  # type: ignore[arg-type]
        min_layover_min=min_layover_min,
        max_layover_min=max_layover_min,
        avoid_night_switch=avoid_night_switch,
        senior_friendly=senior_friendly,
        confirmed_only=confirmed_only,
        sort_by=sort_key,  # type: ignore[arg-type]
        limit=limit,
    )
