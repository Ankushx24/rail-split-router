"""FastAPI entrypoint for the Day 1 Train Split-Quota & Delay-Aware Routing Engine."""

from __future__ import annotations

import os
from datetime import date

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.base import DataSource
from app.adapters.simulator import SimulatorAdapter
from app.models import (
    VALID_TRAVEL_CLASSES,
    CorridorSummary,
    DirectRouteResponse,
    Station,
    Train,
    TrainSummary,
)


def create_adapter() -> DataSource:
    adapter_name = os.getenv("DATA_ADAPTER", "simulator").strip().lower()
    if adapter_name == "simulator":
        seed_state = int(os.getenv("SEED_RANDOM_STATE", "42"))
        return SimulatorAdapter(seed_state=seed_state)
    raise ValueError(
        f"Unsupported DATA_ADAPTER='{adapter_name}'. Day 1 supports: 'simulator'."
    )


adapter: DataSource = create_adapter()

app = FastAPI(
    title="Train Split-Quota & Delay-Aware Routing Engine",
    version="0.1.0",
    description=(
        "Day 1 Foundation API exposing a pluggable DataSource adapter layer over a "
        "deterministic, simulated Delhi–Patna–Howrah mainline & Bhagalpur loop corridor dataset."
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


@app.get("/routes/direct", response_model=DirectRouteResponse, tags=["Routing"])
def search_direct_routes(
    source: str = Query(..., description="Origin station code (e.g., NDLS)"),
    dest: str = Query(..., description="Destination station code (e.g., PNBE)"),
    travel_date_str: str = Query(..., alias="date", description="Journey date (YYYY-MM-DD)"),
    travel_class: str = Query(default="3A", description="Travel class: SL, 3A, 2A, or CC"),
) -> DirectRouteResponse:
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

    results = adapter.find_direct_trains(src, dst, parsed_date, cls_upper)
    return DirectRouteResponse(
        source=src,
        dest=dst,
        date=parsed_date.isoformat(),
        travel_class=cls_upper,  # type: ignore[arg-type]
        count=len(results),
        data_source=adapter.data_source,
        disclaimer=adapter.disclaimer,
        results=results,
    )
