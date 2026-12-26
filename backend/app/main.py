"""FastAPI entrypoint for the Train Split-Quota & Delay-Aware Routing Engine."""

from __future__ import annotations

import os
import time
from datetime import date

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from app.adapters.base import DataSource
from app.adapters.external_api_stub import ExternalApiAdapterStub
from app.adapters.simulator import SimulatorAdapter
from app.cache import TTLCache, make_cache_key
from app.engine.monte_carlo import simulate_transfer_delay
from app.engine.router import RoutingEngine
from app.metrics import MetricsRegistry
from app.models import (
    VALID_SEASONS,
    VALID_SORT_BY,
    VALID_TRAVEL_CLASSES,
    CacheStats,
    CorridorOverviewResponse,
    CorridorSummary,
    DemoCorridor,
    DirectRouteResponse,
    MonteCarloSimulationResponse,
    RouteSearchResponse,
    Station,
    Train,
    TrainSummary,
    TravelClass,
)


DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def parse_cors_origins(raw: str | None = None) -> list[str]:
    """Parse comma-separated CORS_ORIGINS env var without allowing wildcard '*'."""
    source = raw if raw is not None else os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    origins = [
        item.strip().rstrip("/")
        for item in source.split(",")
        if item.strip() and item.strip() != "*"
    ]
    if origins:
        return origins
    return [item.strip() for item in DEFAULT_CORS_ORIGINS.split(",")]


def create_adapter(adapter_name: str | None = None) -> DataSource:
    resolved = (
        adapter_name if adapter_name is not None else os.getenv("DATA_ADAPTER", "simulator")
    ).strip().lower()
    if resolved == "simulator":
        seed_state = int(os.getenv("SEED_RANDOM_STATE", "42"))
        return SimulatorAdapter(seed_state=seed_state)
    if resolved == "external_stub":
        return ExternalApiAdapterStub()
    raise ValueError(
        f"Unsupported DATA_ADAPTER='{resolved}'. "
        "Supported adapters: 'simulator', 'external_stub'."
    )


def create_cache() -> TTLCache:
    ttl_sec = float(os.getenv("CACHE_TTL_SEC", "60"))
    max_size = int(os.getenv("CACHE_MAX_SIZE", "256"))
    return TTLCache(max_size=max_size, ttl_sec=ttl_sec)


adapter: DataSource = create_adapter()
router_engine = RoutingEngine(adapter)
response_cache: TTLCache = create_cache()
metrics_registry: MetricsRegistry = MetricsRegistry()

OPENAPI_TAGS = [
    {
        "name": "System",
        "description": (
            "Service health, active DataSource adapter status, live TTL cache stats, "
            "and Prometheus `/metrics` exposition."
        ),
    },
    {
        "name": "Corridor",
        "description": "Corridor metadata, station directory, train catalog, and full timetables.",
    },
    {
        "name": "Routing",
        "description": (
            "Direct lookup, split-quota & 1-hop time-expanded route search, "
            "and deterministic Monte Carlo transfer-delay simulation."
        ),
    },
]

app = FastAPI(
    title="Train Split-Quota & Delay-Aware Routing Engine",
    version="1.2.0",
    description=(
        "Full-stack routing API comparing **direct trains**, **same-train split-quota stitching** "
        "(`GNWL`/`PQWL`), and **1-hop time-expanded transfers** with analytical log-normal "
        "delay-risk scoring and deterministic Monte Carlo simulation.\n\n"
        "- **Simulated dataset:** Runs by default on a deterministically simulated Delhi–Patna–Howrah "
        "mainline & Bhagalpur/Sahibganj loop corridor (`DATA_ADAPTER=simulator`). No IRCTC scraping or "
        "live ticket data is used.\n"
        "- **Pluggable adapter architecture:** Routing and simulation engines depend only on the "
        "`DataSource` interface (`app.adapters.base`). Set `DATA_ADAPTER=external_stub` to inspect "
        "the structured HTTP `501` live-provider contract."
    ),
    openapi_tags=OPENAPI_TAGS,
    license_info={"name": "MIT"},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def attach_process_time_header(request: Request, call_next):
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        metrics_registry.record_request(request.url.path, 500, elapsed_ms)
        raise
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
    metrics_registry.record_request(request.url.path, response.status_code, elapsed_ms)
    return response


@app.exception_handler(NotImplementedError)
async def handle_adapter_not_implemented(
    _request: Request, exc: NotImplementedError
) -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={
            "error": "adapter_not_implemented",
            "adapter": adapter.name,
            "detail": str(exc),
        },
    )


@app.get(
    "/health",
    response_model=CorridorSummary,
    tags=["System"],
    summary="Health status & live TTL cache stats",
)
def health_check() -> CorridorSummary:
    return CorridorSummary(
        status="ok",
        active_adapter=adapter.name,
        data_source=adapter.data_source,
        station_count=len(adapter.get_stations()),
        train_count=len(adapter.get_trains()),
        disclaimer=adapter.disclaimer,
        cache=CacheStats(**response_cache.stats()),
    )


@app.get(
    "/metrics",
    response_class=PlainTextResponse,
    tags=["System"],
    summary="Prometheus metrics exposition (pure stdlib)",
)
def prometheus_metrics() -> PlainTextResponse:
    body = metrics_registry.render_prometheus(response_cache.stats())
    return PlainTextResponse(
        content=body,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


DEMO_CORRIDORS: list[DemoCorridor] = [
    DemoCorridor(
        label="NDLS → BGP",
        source="NDLS",
        dest="BGP",
        description="Mainline + Sahibganj loop branch with split-quota & Patna/Kiul hubs",
        default_class="3A",
        default_season="fog",
    ),
    DemoCorridor(
        label="NDLS → HWH",
        source="NDLS",
        dest="HWH",
        description="Full trunk corridor comparing direct Rajdhani/SF vs 1-hop transfers",
        default_class="3A",
        default_season="fog",
    ),
    DemoCorridor(
        label="NDLS → PNBE",
        source="NDLS",
        dest="PNBE",
        description="High-demand overnight route ideal for split-quota & fog-delay inspection",
        default_class="3A",
        default_season="fog",
    ),
    DemoCorridor(
        label="PNBE → HWH",
        source="PNBE",
        dest="HWH",
        description="Eastern mainline & Malda loop corridor options",
        default_class="3A",
        default_season="normal",
    ),
]


@app.get(
    "/corridor/overview",
    response_model=CorridorOverviewResponse,
    tags=["Corridor"],
    summary="Corridor summary & demo presets",
)
def corridor_overview() -> CorridorOverviewResponse:
    stations = adapter.get_stations()
    trains = adapter.get_trains()

    branch_counts: dict[str, int] = {}
    for station in stations:
        branch_counts[station.branch] = branch_counts.get(station.branch, 0) + 1

    train_type_counts: dict[str, int] = {}
    overnight_count = 0
    for train in trains:
        train_type_counts[train.train_type] = train_type_counts.get(train.train_type, 0) + 1
        if train.stops[-1].day_offset > train.stops[0].day_offset:
            overnight_count += 1

    loop_stations = branch_counts.get("loop", 0)
    mainline_stations = branch_counts.get("mainline", 0)
    route_variants = [
        f"Mainline ({mainline_stations} stations): NDLS–CNB–PRYJ–DDU–PNBE–KIUL–JSME–ASN–HWH",
        f"Sahibganj / Bhagalpur Loop ({loop_stations} stations): KIUL–JMP–BGP–SBG–MLDT",
        f"{overnight_count} overnight trains crossing midnight (day_offset rollover)",
        "Routing strategies: DIRECT, SPLIT_QUOTA_SAME_TRAIN, and TRANSFER_1HOP",
    ]

    return CorridorOverviewResponse(
        corridor_name="Delhi–Patna–Howrah Mainline & Bhagalpur Loop",
        active_adapter=adapter.name,
        data_source=adapter.data_source,
        disclaimer=adapter.disclaimer,
        station_count=len(stations),
        train_count=len(trains),
        overnight_train_count=overnight_count,
        branch_counts=branch_counts,
        train_type_counts=train_type_counts,
        route_variants=route_variants,
        demo_corridors=DEMO_CORRIDORS,
    )


@app.get(
    "/stations",
    response_model=list[Station],
    tags=["Corridor"],
    summary="List or search corridor stations",
)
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


@app.get(
    "/trains",
    response_model=list[TrainSummary],
    tags=["Corridor"],
    summary="List trains with optional type filter",
)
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


@app.get(
    "/trains/{train_no}",
    response_model=Train,
    tags=["Corridor"],
    summary="Fetch full timetable & delay profile for a train",
)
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


@app.get(
    "/routes/direct",
    response_model=DirectRouteResponse,
    tags=["Routing"],
    summary="Find direct trains between two stations",
)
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


@app.get(
    "/routes/search",
    response_model=RouteSearchResponse,
    tags=["Routing"],
    summary="Search direct, split-quota & 1-hop routes (cached)",
)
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

    cache_key = make_cache_key(
        "routes_search",
        adapter=adapter.name,
        source=src,
        dest=dst,
        date=parsed_date.isoformat(),
        travel_class=cls_upper,
        season=season_key,
        min_layover_min=min_layover_min,
        max_layover_min=max_layover_min,
        avoid_night_switch=avoid_night_switch,
        senior_friendly=senior_friendly,
        confirmed_only=confirmed_only,
        sort_by=sort_key,
        limit=limit,
    )
    cached = response_cache.get(cache_key)
    if cached is not None:
        return cached

    result = router_engine.search(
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
    response_cache.set(cache_key, result)
    return result


@app.get(
    "/routes/simulate",
    response_model=MonteCarloSimulationResponse,
    tags=["Routing"],
    summary="Run Monte Carlo transfer-delay simulation (cached)",
)
def simulate_route_delay(
    train_no: str = Query(..., description="Inbound train number (e.g., 12310)"),
    season: str = Query(default="fog", description="Delay profile season: normal or fog"),
    layover_min: int = Query(..., description="Transfer layover buffer in minutes (1..720)"),
    trials: int = Query(default=2000, description="Number of Monte Carlo trials (500..10000)"),
    seed: int = Query(default=42, description="Deterministic PRNG seed"),
) -> MonteCarloSimulationResponse:
    season_key = season.strip().lower()
    if season_key not in VALID_SEASONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid season '{season}'. Allowed values: {', '.join(VALID_SEASONS)}.",
        )

    if not (1 <= layover_min <= 720):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid layover_min '{layover_min}'. Must be between 1 and 720 minutes.",
        )

    if not (500 <= trials <= 10000):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid trials '{trials}'. Must be between 500 and 10000.",
        )

    train_id = train_no.strip()
    train = adapter.get_train(train_id)
    if train is None:
        raise HTTPException(status_code=404, detail=f"Train '{train_id}' not found.")

    cache_key = make_cache_key(
        "routes_simulate",
        adapter=adapter.name,
        train_no=train.train_no,
        season=season_key,
        layover_min=layover_min,
        trials=trials,
        seed=seed,
    )
    cached = response_cache.get(cache_key)
    if cached is not None:
        return cached

    metrics = adapter.get_delay_profile(train.train_no, season_key)
    sim = simulate_transfer_delay(
        median_min=metrics.median_min,
        p90_min=metrics.p90_min,
        layover_min=layover_min,
        trials=trials,
        seed=seed,
        season=season_key,  # type: ignore[arg-type]
    )

    result = MonteCarloSimulationResponse(
        train_no=train.train_no,
        train_name=train.name,
        train_type=train.train_type,
        season=season_key,  # type: ignore[arg-type]
        layover_min=layover_min,
        trials=trials,
        seed=seed,
        input_median_min=metrics.median_min,
        input_p90_min=metrics.p90_min,
        analytical_miss_prob=sim.analytical_miss_prob,
        simulated_miss_prob=sim.simulated_miss_prob,
        abs_diff=sim.abs_diff,
        risk_tier=sim.risk_tier,
        risk_reason=sim.risk_reason,
        p50_min=sim.p50_min,
        p75_min=sim.p75_min,
        p90_min=sim.p90_min,
        p95_min=sim.p95_min,
        max_sample_min=sim.max_sample_min,
        histogram=sim.histogram,
        layover_sensitivity=sim.layover_sensitivity,
        data_source=adapter.data_source,
        disclaimer=adapter.disclaimer,
    )
    response_cache.set(cache_key, result)
    return result
