"""Pydantic schemas for the Day 1 foundation API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TravelClass = Literal["SL", "3A", "2A", "CC"]
VALID_TRAVEL_CLASSES: tuple[str, ...] = ("SL", "3A", "2A", "CC")
AvailabilityStatus = Literal["CNF", "RAC", "WL"]
QuotaType = Literal["GNWL", "PQWL"]
Season = Literal["normal", "fog"]
VALID_SEASONS: tuple[str, ...] = ("normal", "fog")
StrategyType = Literal["DIRECT", "SPLIT_QUOTA_SAME_TRAIN", "TRANSFER_1HOP"]
RiskTier = Literal["LOW", "MEDIUM", "HIGH", "SAME_TRAIN"]
SortBy = Literal["recommended", "fastest", "cheapest", "safest"]
VALID_SORT_BY: tuple[str, ...] = ("recommended", "fastest", "cheapest", "safest")


class Station(BaseModel):
    code: str = Field(..., description="Indian Railways station code (e.g., NDLS)")
    name: str
    state: str
    zone: str
    branch: str
    is_junction: bool
    km_marker: int = Field(..., ge=0, description="Approximate corridor km marker from NDLS")


class DelayMetrics(BaseModel):
    median_min: int = Field(..., ge=0)
    p90_min: int = Field(..., ge=0)


class DelayProfile(BaseModel):
    normal: DelayMetrics
    fog: DelayMetrics


class TrainStop(BaseModel):
    station_code: str
    arrival_min: int = Field(..., ge=0, lt=1440, description="Minutes after midnight (0-1439)")
    departure_min: int = Field(..., ge=0, lt=1440, description="Minutes after midnight (0-1439)")
    day_offset: int = Field(..., ge=0, description="0-based day offset from train origin departure")
    halt_min: int = Field(..., ge=0)
    distance_km: int = Field(..., ge=0)


class Train(BaseModel):
    train_no: str
    name: str
    train_type: str
    days_of_run: list[str]
    classes: list[TravelClass]
    stops: list[TrainStop]
    delay_profile: DelayProfile


class TrainSummary(BaseModel):
    train_no: str
    name: str
    train_type: str
    origin: str
    destination: str
    days_of_run: list[str]
    classes: list[TravelClass]
    stops_count: int
    total_distance_km: int
    delay_profile: DelayProfile


class AvailabilitySnapshot(BaseModel):
    train_no: str
    from_code: str
    to_code: str
    travel_class: TravelClass
    travel_date: str
    status: AvailabilityStatus
    status_detail: str = Field(..., description="Human-readable status (e.g., CNF, RAC 12, WL 24)")
    position: int | None = Field(default=None, ge=1, description="RAC/WL queue position when not CNF")
    quota: QuotaType
    confirmation_probability: float = Field(..., ge=0.0, le=1.0)
    rush_factor: str = Field(..., description="normal, weekend, or festival")
    simulated: bool = True


class DirectTrainResult(BaseModel):
    train_no: str
    name: str
    train_type: str
    source: str
    dest: str
    travel_date: str
    travel_class: TravelClass
    departure_time: str = Field(..., description="HH:MM (24-hour)")
    arrival_time: str = Field(..., description="HH:MM (24-hour)")
    departure_day_offset: int = Field(..., ge=0)
    arrival_day_offset: int = Field(..., ge=0)
    duration_min: int = Field(..., gt=0)
    duration_label: str = Field(..., description="Formatted duration such as 12h 15m")
    distance_km: int = Field(..., gt=0)
    stops_count: int = Field(..., ge=2, description="Number of stops from source to dest inclusive")
    estimated_fare_inr: int = Field(..., gt=0)
    availability: AvailabilitySnapshot
    delay_profile: DelayProfile


class DirectRouteResponse(BaseModel):
    source: str
    dest: str
    date: str
    travel_class: TravelClass
    count: int
    data_source: str
    disclaimer: str
    results: list[DirectTrainResult]


class CacheStats(BaseModel):
    entries: int = Field(..., ge=0)
    hits: int = Field(..., ge=0)
    misses: int = Field(..., ge=0)
    hit_rate: float = Field(..., ge=0.0, le=1.0)
    ttl_sec: float = Field(..., ge=0.0)
    max_size: int = Field(..., ge=0)


class CorridorSummary(BaseModel):
    status: str
    active_adapter: str
    data_source: str
    station_count: int
    train_count: int
    disclaimer: str
    cache: CacheStats


class RouteLeg(BaseModel):
    train_no: str
    name: str
    train_type: str
    from_code: str
    to_code: str
    travel_date: str
    travel_class: TravelClass
    departure_time: str = Field(..., description="HH:MM (24-hour)")
    arrival_time: str = Field(..., description="HH:MM (24-hour)")
    departure_day_offset: int = Field(..., ge=0)
    arrival_day_offset: int = Field(..., ge=0)
    duration_min: int = Field(..., gt=0)
    duration_label: str
    distance_km: int = Field(..., gt=0)
    stops_count: int = Field(..., ge=2)
    fare_inr: int = Field(..., gt=0)
    from_halt_min: int = Field(..., ge=0)
    to_halt_min: int = Field(..., ge=0)
    availability: AvailabilitySnapshot
    delay_profile: DelayProfile


class DelayRisk(BaseModel):
    season: Season
    risk_tier: RiskTier
    miss_probability: float = Field(..., ge=0.0, le=1.0)
    layover_min: int | None = None
    inbound_median_min: int | None = None
    inbound_p90_min: int | None = None
    effective_buffer_min: int | None = None
    risk_reason: str


class ScoreBreakdown(BaseModel):
    availability_score: float
    duration_score: float
    fare_score: float
    reliability_score: float
    transfer_penalty: float


class JourneyOption(BaseModel):
    journey_id: str
    strategy: StrategyType
    same_train: bool
    hub_station: str | None = None
    layover_min: int | None = None
    is_night_switch: bool = False
    total_duration_min: int = Field(..., gt=0)
    total_duration_label: str
    total_distance_km: int = Field(..., gt=0)
    total_fare_inr: int = Field(..., gt=0)
    direct_fare_diff_inr: int | None = None
    overall_status: str
    legs: list[RouteLeg] = Field(..., min_length=1)
    delay_risk: DelayRisk
    score: float = Field(..., ge=0.0, le=100.0)
    score_breakdown: ScoreBreakdown
    warnings: list[str] = Field(default_factory=list)


class RouteSearchResponse(BaseModel):
    source: str
    dest: str
    date: str
    travel_class: TravelClass
    season: Season
    sort_by: SortBy
    min_layover_min: int
    max_layover_min: int
    avoid_night_switch: bool
    senior_friendly: bool
    confirmed_only: bool
    count: int
    total_candidates: int
    strategy_counts: dict[str, int]
    filtered_out_counts: dict[str, int]
    warnings: list[str] = Field(default_factory=list)
    data_source: str
    disclaimer: str
    results: list[JourneyOption]


class HistogramBin(BaseModel):
    label: str
    start_min: int
    end_min: int | None = None
    count: int = Field(..., ge=0)
    pct: float = Field(..., ge=0.0, le=100.0)
    cumulative_pct: float = Field(..., ge=0.0, le=100.0)


class LayoverSensitivityPoint(BaseModel):
    layover_min: int = Field(..., gt=0)
    analytical_miss_prob: float = Field(..., ge=0.0, le=1.0)
    simulated_miss_prob: float = Field(..., ge=0.0, le=1.0)


class MonteCarloSimulationResponse(BaseModel):
    train_no: str
    train_name: str
    train_type: str
    season: Season
    layover_min: int = Field(..., ge=1, le=720)
    trials: int = Field(..., ge=500, le=10000)
    seed: int
    input_median_min: int = Field(..., ge=0)
    input_p90_min: int = Field(..., ge=0)
    analytical_miss_prob: float = Field(..., ge=0.0, le=1.0)
    simulated_miss_prob: float = Field(..., ge=0.0, le=1.0)
    abs_diff: float = Field(..., ge=0.0, le=1.0)
    risk_tier: RiskTier
    risk_reason: str
    p50_min: float = Field(..., ge=0.0)
    p75_min: float = Field(..., ge=0.0)
    p90_min: float = Field(..., ge=0.0)
    p95_min: float = Field(..., ge=0.0)
    max_sample_min: float = Field(..., ge=0.0)
    histogram: list[HistogramBin]
    layover_sensitivity: list[LayoverSensitivityPoint]
    data_source: str
    disclaimer: str


class DemoCorridor(BaseModel):
    label: str
    source: str
    dest: str
    description: str
    default_class: TravelClass = "3A"
    default_season: Season = "fog"


class CorridorOverviewResponse(BaseModel):
    corridor_name: str
    active_adapter: str
    data_source: str
    disclaimer: str
    station_count: int
    train_count: int
    overnight_train_count: int
    branch_counts: dict[str, int]
    train_type_counts: dict[str, int]
    route_variants: list[str]
    demo_corridors: list[DemoCorridor]
