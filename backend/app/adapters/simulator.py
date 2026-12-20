"""Deterministic SimulatorAdapter backed by corridor_seed.json."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import cast

from app.adapters.base import DataSource
from app.models import (
    AvailabilitySnapshot,
    AvailabilityStatus,
    DelayMetrics,
    DirectTrainResult,
    QuotaType,
    Station,
    Train,
    TravelClass,
)
from app.utils import (
    CLASS_BASE_RATE,
    MIN_FARE_INR,
    TRAIN_TYPE_SUPPLEMENT,
    estimate_telescopic_fare,
    format_duration,
    format_hhmm,
)

DEFAULT_SEED_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "corridor_seed.json"

_format_hhmm = format_hhmm
_format_duration = format_duration
_estimate_telescopic_fare = estimate_telescopic_fare


def _classify_rush(travel_date: date) -> str:
    month_day = (travel_date.month, travel_date.day)
    # Approximate high-demand North-Eastern Indian corridor travel windows.
    is_festival = (
        (10, 25) <= month_day <= (11, 15)
        or month_day >= (12, 20)
        or month_day <= (1, 3)
        or (3, 10) <= month_day <= (3, 20)
    )
    if is_festival:
        return "festival"
    if travel_date.weekday() in {4, 5, 6}:  # Fri, Sat, Sun
        return "weekend"
    return "normal"


class SimulatorAdapter(DataSource):
    """Reads static corridor_seed.json and synthesizes deterministic availability."""

    def __init__(self, seed_path: Path | str | None = None, seed_state: int = 42) -> None:
        self._seed_path = Path(seed_path) if seed_path is not None else DEFAULT_SEED_PATH
        self._seed_state = seed_state
        if not self._seed_path.exists():
            raise FileNotFoundError(
                f"Corridor seed file not found at {self._seed_path}. "
                "Run `python scripts/seed_corridor.py` first."
            )

        with self._seed_path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)

        self._data_source: str = payload.get("data_source", "simulated_corridor_seed")
        self._disclaimer: str = payload.get(
            "disclaimer",
            "Static corridor dataset with simulated availability and delay parameters "
            "for routing algorithm development and testing.",
        )
        self._stations: list[Station] = [Station.model_validate(s) for s in payload["stations"]]
        self._station_map: dict[str, Station] = {s.code: s for s in self._stations}
        self._trains: list[Train] = [Train.model_validate(t) for t in payload["trains"]]
        self._train_map: dict[str, Train] = {t.train_no: t for t in self._trains}

    @property
    def name(self) -> str:
        return "simulator"

    @property
    def data_source(self) -> str:
        return self._data_source

    @property
    def disclaimer(self) -> str:
        return self._disclaimer

    def get_stations(self) -> list[Station]:
        return list(self._stations)

    def get_station(self, code: str) -> Station | None:
        return self._station_map.get(code.upper())

    def get_trains(self) -> list[Train]:
        return list(self._trains)

    def get_train(self, train_no: str) -> Train | None:
        return self._train_map.get(train_no.strip())

    def _deterministic_score(self, *parts: str) -> float:
        digest = hashlib.sha256("|".join(parts).encode("utf-8")).digest()
        value = int.from_bytes(digest[:8], "big")
        return value / float(2**64 - 1)

    def get_availability(
        self,
        train_no: str,
        from_code: str,
        to_code: str,
        travel_class: str,
        travel_date: date,
    ) -> AvailabilitySnapshot:
        train = self.get_train(train_no)
        if train is None:
            raise KeyError(f"Unknown train_no: {train_no}")

        from_upper = from_code.upper()
        to_upper = to_code.upper()
        cls_upper = cast(TravelClass, travel_class.upper())

        stop_codes = [s.station_code for s in train.stops]
        if from_upper not in stop_codes or to_upper not in stop_codes:
            raise ValueError(f"Train {train_no} does not stop at {from_upper} and {to_upper}")
        from_idx = stop_codes.index(from_upper)
        to_idx = stop_codes.index(to_upper)
        if from_idx >= to_idx:
            raise ValueError(f"Stop {from_upper} does not precede {to_upper} on train {train_no}")

        # GNWL applies from the origin station; intermediate boarding falls into PQWL.
        quota: QuotaType = "GNWL" if from_idx == 0 else "PQWL"
        rush_factor = _classify_rush(travel_date)

        # Base congestion score in [0.0, 1.0]. Higher = more congested.
        roll = self._deterministic_score(
            str(self._seed_state),
            train_no,
            from_upper,
            to_upper,
            cls_upper,
            travel_date.isoformat(),
        )
        rush_bias = {"normal": 0.0, "weekend": 0.16, "festival": 0.30}[rush_factor]
        quota_bias = 0.08 if quota == "PQWL" else 0.0
        class_bias = {"SL": 0.10, "3A": 0.08, "2A": 0.02, "CC": -0.05}.get(cls_upper, 0.0)
        congestion = min(0.99, max(0.0, roll + rush_bias + quota_bias + class_bias))

        status: AvailabilityStatus
        position: int | None
        if congestion < 0.45:
            status = "CNF"
            position = None
            status_detail = "CNF"
            conf_prob = round(0.96 - congestion * 0.12, 2)
        elif congestion < 0.68:
            status = "RAC"
            position = 1 + int(((congestion - 0.45) / 0.23) * 34)
            status_detail = f"RAC {position}"
            conf_prob = round(0.84 - (position / 35) * 0.22, 2)
        else:
            status = "WL"
            position = 1 + int(((congestion - 0.68) / 0.31) * 79)
            status_detail = f"WL {position}"
            conf_prob = round(max(0.08, 0.60 - (position / 80) * 0.50), 2)

        return AvailabilitySnapshot(
            train_no=train.train_no,
            from_code=from_upper,
            to_code=to_upper,
            travel_class=cls_upper,
            travel_date=travel_date.isoformat(),
            status=status,
            status_detail=status_detail,
            position=position,
            quota=quota,
            confirmation_probability=conf_prob,
            rush_factor=rush_factor,
            simulated=True,
        )

    def get_delay_profile(self, train_no: str, season: str = "normal") -> DelayMetrics:
        train = self.get_train(train_no)
        if train is None:
            raise KeyError(f"Unknown train_no: {train_no}")
        season_key = season.lower()
        if season_key not in {"normal", "fog"}:
            raise ValueError(f"Unsupported season '{season}'. Expected 'normal' or 'fog'.")
        return getattr(train.delay_profile, season_key)

    def find_direct_trains(
        self,
        source: str,
        dest: str,
        travel_date: date,
        travel_class: str = "3A",
    ) -> list[DirectTrainResult]:
        src = source.upper()
        dst = dest.upper()
        cls_upper = cast(TravelClass, travel_class.upper())
        weekday = travel_date.strftime("%a")

        results: list[tuple[int, int, DirectTrainResult]] = []
        for train in self._trains:
            if weekday not in train.days_of_run:
                continue
            if cls_upper not in train.classes:
                continue

            stop_index = {stop.station_code: idx for idx, stop in enumerate(train.stops)}
            if src not in stop_index or dst not in stop_index:
                continue
            src_idx = stop_index[src]
            dst_idx = stop_index[dst]
            if src_idx >= dst_idx:
                continue

            dep_stop = train.stops[src_idx]
            arr_stop = train.stops[dst_idx]
            dep_abs = dep_stop.day_offset * 1440 + dep_stop.departure_min
            arr_abs = arr_stop.day_offset * 1440 + arr_stop.arrival_min
            duration_min = arr_abs - dep_abs
            distance_km = arr_stop.distance_km - dep_stop.distance_km
            fare = _estimate_telescopic_fare(distance_km, cls_upper, train.train_type)
            availability = self.get_availability(train.train_no, src, dst, cls_upper, travel_date)

            result = DirectTrainResult(
                train_no=train.train_no,
                name=train.name,
                train_type=train.train_type,
                source=src,
                dest=dst,
                travel_date=travel_date.isoformat(),
                travel_class=cls_upper,
                departure_time=_format_hhmm(dep_stop.departure_min),
                arrival_time=_format_hhmm(arr_stop.arrival_min),
                departure_day_offset=dep_stop.day_offset,
                arrival_day_offset=arr_stop.day_offset,
                duration_min=duration_min,
                duration_label=_format_duration(duration_min),
                distance_km=distance_km,
                stops_count=(dst_idx - src_idx) + 1,
                estimated_fare_inr=fare,
                availability=availability,
                delay_profile=train.delay_profile,
            )
            results.append((duration_min, dep_abs, result))

        results.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in results]
