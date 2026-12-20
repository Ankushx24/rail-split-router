"""Shared fare estimation and schedule formatting helpers."""

from __future__ import annotations

# Approximate telescopic fare rates (INR/km) shared across /routes/direct and /routes/search.
CLASS_BASE_RATE: dict[str, tuple[float, float, float]] = {
    # (<= 500 km, 501-1000 km, > 1000 km)
    "SL": (0.62, 0.56, 0.50),
    "3A": (1.65, 1.48, 1.32),
    "2A": (2.35, 2.12, 1.90),
    "CC": (1.55, 1.42, 1.30),
}

TRAIN_TYPE_SUPPLEMENT: dict[str, dict[str, int]] = {
    "Rajdhani": {"SL": 0, "3A": 420, "2A": 560, "CC": 0},
    "Vande Bharat": {"SL": 0, "3A": 0, "2A": 0, "CC": 380},
    "Superfast": {"SL": 45, "3A": 120, "2A": 165, "CC": 110},
    "Mail/Express": {"SL": 20, "3A": 65, "2A": 95, "CC": 60},
}

MIN_FARE_INR: dict[str, int] = {
    "SL": 145,
    "3A": 505,
    "2A": 710,
    "CC": 395,
}


def format_hhmm(minutes_after_midnight: int) -> str:
    hours = (minutes_after_midnight % 1440) // 60
    mins = minutes_after_midnight % 60
    return f"{hours:02d}:{mins:02d}"


def format_duration(duration_min: int) -> str:
    hours, mins = divmod(duration_min, 60)
    return f"{hours}h {mins:02d}m"


def estimate_telescopic_fare(distance_km: int, travel_class: str, train_type: str) -> int:
    r1, r2, r3 = CLASS_BASE_RATE[travel_class]
    slab1 = min(distance_km, 500)
    slab2 = min(max(distance_km - 500, 0), 500)
    slab3 = max(distance_km - 1000, 0)
    base = slab1 * r1 + slab2 * r2 + slab3 * r3
    supplement = TRAIN_TYPE_SUPPLEMENT.get(train_type, {}).get(travel_class, 0)
    raw_fare = round((base + supplement) / 5) * 5
    return max(MIN_FARE_INR[travel_class], raw_fare)
