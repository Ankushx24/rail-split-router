"""Pydantic schemas for the Day 1 foundation API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TravelClass = Literal["SL", "3A", "2A", "CC"]
VALID_TRAVEL_CLASSES: tuple[str, ...] = ("SL", "3A", "2A", "CC")
AvailabilityStatus = Literal["CNF", "RAC", "WL"]
QuotaType = Literal["GNWL", "PQWL"]
Season = Literal["normal", "fog"]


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


class CorridorSummary(BaseModel):
    status: str
    active_adapter: str
    data_source: str
    station_count: int
    train_count: int
    disclaimer: str
