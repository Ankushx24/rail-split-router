"""Pure-stdlib integrity validator for backend/data/corridor_seed.json.

Validates the static corridor dataset against the schema and invariants expected
by SimulatorAdapter and RoutingEngine, using only the Python standard library.

Exits 0 when valid and 1 on any violation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "corridor_seed.json"

VALID_DAYS = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}
VALID_CLASSES = {"SL", "3A", "2A", "CC"}
DEMO_CORRIDORS: tuple[tuple[str, str], ...] = (
    ("NDLS", "BGP"),
    ("NDLS", "HWH"),
    ("NDLS", "PNBE"),
    ("PNBE", "HWH"),
)

# Mirrors backend/app/utils.py so this script stays strictly pure stdlib.
CLASS_BASE_RATE: dict[str, tuple[float, float, float]] = {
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


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _estimate_telescopic_fare(distance_km: int, travel_class: str, train_type: str) -> int:
    r1, r2, r3 = CLASS_BASE_RATE[travel_class]
    slab1 = min(distance_km, 500)
    slab2 = min(max(distance_km - 500, 0), 500)
    slab3 = max(distance_km - 1000, 0)
    base = slab1 * r1 + slab2 * r2 + slab3 * r3
    supplement = TRAIN_TYPE_SUPPLEMENT.get(train_type, {}).get(travel_class, 0)
    raw_fare = round((base + supplement) / 5) * 5
    return max(MIN_FARE_INR[travel_class], raw_fare)


def validate_seed(seed_path: Path = DEFAULT_SEED_PATH) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    stats: dict[str, Any] = {
        "seed_path": str(seed_path),
        "station_count": 0,
        "train_count": 0,
        "pivot_station_count": 0,
        "junction_count": 0,
        "fare_checks": 0,
        "demo_corridors": {},
    }

    if not seed_path.exists():
        return [f"Seed file not found: {seed_path}"], stats

    try:
        with seed_path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except Exception as exc:
        return [f"Failed to parse JSON at {seed_path}: {exc}"], stats

    if not isinstance(payload, dict):
        return ["Top-level seed JSON must be an object."], stats

    for key in ("data_source", "disclaimer"):
        if not _is_nonempty_str(payload.get(key)):
            errors.append(f"Top-level '{key}' must be a non-empty string.")

    stations = payload.get("stations")
    trains = payload.get("trains")
    if not isinstance(stations, list) or not stations:
        errors.append("Top-level 'stations' must be a non-empty list.")
        return errors, stats
    if not isinstance(trains, list) or not trains:
        errors.append("Top-level 'trains' must be a non-empty list.")
        return errors, stats

    # 1. Stations: schema & uniqueness
    station_codes: set[str] = set()
    junction_codes: set[str] = set()
    for idx, station in enumerate(stations):
        if not isinstance(station, dict):
            errors.append(f"stations[{idx}] must be an object.")
            continue
        code = station.get("code")
        if not _is_nonempty_str(code):
            errors.append(f"stations[{idx}].code must be a non-empty string.")
            continue
        if code in station_codes:
            errors.append(f"Duplicate station code: '{code}'.")
        station_codes.add(code)

        for str_field in ("name", "state", "zone", "branch"):
            if not _is_nonempty_str(station.get(str_field)):
                errors.append(f"Station '{code}': '{str_field}' must be a non-empty string.")

        is_junction = station.get("is_junction")
        if not isinstance(is_junction, bool):
            errors.append(f"Station '{code}': 'is_junction' must be a boolean.")
        elif is_junction:
            junction_codes.add(code)

        km_marker = station.get("km_marker")
        if not _is_int(km_marker) or km_marker < 0:
            errors.append(f"Station '{code}': 'km_marker' must be a non-negative integer.")

    stats["station_count"] = len(station_codes)
    stats["junction_count"] = len(junction_codes)

    # 2. Optional explicit pivot station list (if present in seed)
    explicit_pivots: set[str] = set()
    for pivot_key in ("pivots", "pivot_stations"):
        if pivot_key in payload:
            raw_pivots = payload[pivot_key]
            if not isinstance(raw_pivots, list):
                errors.append(f"Top-level '{pivot_key}' must be a list when present.")
            else:
                for p in raw_pivots:
                    code = p.get("station_code") if isinstance(p, dict) else p
                    if not _is_nonempty_str(code) or code not in station_codes:
                        errors.append(f"Invalid pivot station code in '{pivot_key}': {code!r}.")
                    else:
                        explicit_pivots.add(code)

    # 3. Trains: schema, stops, monotonic times/day_offsets, fares, delay profiles, pivots
    train_nos: set[str] = set()
    intermediate_pivots: set[str] = set()
    fare_checks = 0
    valid_trains: list[dict[str, Any]] = []

    for idx, train in enumerate(trains):
        if not isinstance(train, dict):
            errors.append(f"trains[{idx}] must be an object.")
            continue
        tno = train.get("train_no")
        if not _is_nonempty_str(tno):
            errors.append(f"trains[{idx}].train_no must be a non-empty string.")
            continue
        if tno in train_nos:
            errors.append(f"Duplicate train_no: '{tno}'.")
        train_nos.add(tno)

        for str_field in ("name", "train_type"):
            if not _is_nonempty_str(train.get(str_field)):
                errors.append(f"Train '{tno}': '{str_field}' must be a non-empty string.")

        days = train.get("days_of_run")
        if not isinstance(days, list) or not days:
            errors.append(f"Train '{tno}': 'days_of_run' must be a non-empty list.")
        elif not set(days).issubset(VALID_DAYS):
            bad_days = sorted(set(days) - VALID_DAYS)
            errors.append(f"Train '{tno}': invalid days_of_run entries {bad_days}.")

        classes = train.get("classes")
        if not isinstance(classes, list) or not classes:
            errors.append(f"Train '{tno}': 'classes' must be a non-empty list.")
        elif not set(classes).issubset(VALID_CLASSES):
            bad_classes = sorted(set(classes) - VALID_CLASSES)
            errors.append(f"Train '{tno}': invalid classes entries {bad_classes}.")

        # Delay profile validation: non-degenerate median_min > 0 and p90_min >= median_min
        delay_profile = train.get("delay_profile")
        if not isinstance(delay_profile, dict):
            errors.append(f"Train '{tno}': 'delay_profile' must be an object.")
        else:
            for season in ("normal", "fog"):
                metrics = delay_profile.get(season)
                if not isinstance(metrics, dict):
                    errors.append(f"Train '{tno}': delay_profile.{season} must be an object.")
                    continue
                med = metrics.get("median_min")
                p90 = metrics.get("p90_min")
                if not _is_int(med) or med <= 0:
                    errors.append(
                        f"Train '{tno}': delay_profile.{season}.median_min must be > 0 (got {med!r})."
                    )
                if not _is_int(p90) or p90 <= 0:
                    errors.append(
                        f"Train '{tno}': delay_profile.{season}.p90_min must be > 0 (got {p90!r})."
                    )
                if _is_int(med) and _is_int(p90) and p90 < med:
                    errors.append(
                        f"Train '{tno}': delay_profile.{season}.p90_min ({p90}) < median_min ({med})."
                    )

        # Stops validation
        stops = train.get("stops")
        if not isinstance(stops, list) or len(stops) < 2:
            errors.append(f"Train '{tno}': 'stops' must contain at least 2 stops.")
            continue

        seen_stops: set[str] = set()
        prev_day = -1
        prev_dep_abs = -1
        prev_dist = -1
        stops_ok = True

        for s_idx, stop in enumerate(stops):
            if not isinstance(stop, dict):
                errors.append(f"Train '{tno}' stops[{s_idx}] must be an object.")
                stops_ok = False
                continue

            scode = stop.get("station_code")
            if not _is_nonempty_str(scode) or scode not in station_codes:
                errors.append(
                    f"Train '{tno}' stops[{s_idx}]: invalid station_code {scode!r}."
                )
                stops_ok = False
            else:
                if scode in seen_stops:
                    errors.append(f"Train '{tno}': duplicate stop station '{scode}'.")
                    stops_ok = False
                seen_stops.add(scode)
                if 0 < s_idx < len(stops) - 1:
                    intermediate_pivots.add(scode)

            arr = stop.get("arrival_min")
            dep = stop.get("departure_min")
            day_off = stop.get("day_offset")
            halt = stop.get("halt_min")
            dist = stop.get("distance_km")

            if not (_is_int(arr) and 0 <= arr < 1440):
                errors.append(f"Train '{tno}' stop {scode!r}: invalid arrival_min {arr!r}.")
                stops_ok = False
                continue
            if not (_is_int(dep) and 0 <= dep < 1440):
                errors.append(f"Train '{tno}' stop {scode!r}: invalid departure_min {dep!r}.")
                stops_ok = False
                continue
            if not (_is_int(day_off) and day_off >= 0):
                errors.append(f"Train '{tno}' stop {scode!r}: invalid day_offset {day_off!r}.")
                stops_ok = False
                continue
            if not (_is_int(halt) and halt >= 0):
                errors.append(f"Train '{tno}' stop {scode!r}: invalid halt_min {halt!r}.")
                stops_ok = False
                continue
            if not (_is_int(dist) and dist >= 0):
                errors.append(f"Train '{tno}' stop {scode!r}: invalid distance_km {dist!r}.")
                stops_ok = False
                continue

            arr_abs = day_off * 1440 + arr
            dep_abs = day_off * 1440 + dep
            if dep_abs - arr_abs != halt:
                errors.append(
                    f"Train '{tno}' stop {scode}: halt_min ({halt}) != dep_abs - arr_abs ({dep_abs - arr_abs})."
                )
                stops_ok = False

            if s_idx == 0:
                if dist != 0:
                    errors.append(f"Train '{tno}' origin {scode}: distance_km must be 0 (got {dist}).")
                    stops_ok = False
                if halt != 0:
                    errors.append(f"Train '{tno}' origin {scode}: halt_min must be 0 (got {halt}).")
                    stops_ok = False
            else:
                if day_off < prev_day:
                    errors.append(
                        f"Train '{tno}' stop {scode}: day_offset ({day_off}) regressed from {prev_day}."
                    )
                    stops_ok = False
                if arr_abs <= prev_dep_abs:
                    errors.append(
                        f"Train '{tno}' stop {scode}: arrival ({arr_abs}) <= previous departure ({prev_dep_abs})."
                    )
                    stops_ok = False
                if dist <= prev_dist:
                    errors.append(
                        f"Train '{tno}' stop {scode}: distance_km ({dist}) <= previous ({prev_dist})."
                    )
                    stops_ok = False

            if s_idx == len(stops) - 1 and halt != 0:
                errors.append(f"Train '{tno}' terminal {scode}: halt_min must be 0 (got {halt}).")
                stops_ok = False

            prev_day = day_off
            prev_dep_abs = dep_abs
            prev_dist = dist

        # Positive fare validation across consecutive segments and full run for each class
        if stops_ok and isinstance(classes, list) and _is_nonempty_str(train.get("train_type")):
            train_type = train["train_type"]
            for cls in classes:
                if cls not in VALID_CLASSES:
                    continue
                total_dist = stops[-1]["distance_km"] - stops[0]["distance_km"]
                if total_dist <= 0:
                    errors.append(f"Train '{tno}': non-positive total distance {total_dist}.")
                    continue
                full_fare = _estimate_telescopic_fare(total_dist, cls, train_type)
                fare_checks += 1
                if full_fare <= 0:
                    errors.append(f"Train '{tno}' ({cls}): non-positive full fare {full_fare}.")

                for i in range(len(stops) - 1):
                    seg_dist = stops[i + 1]["distance_km"] - stops[i]["distance_km"]
                    if seg_dist <= 0:
                        errors.append(
                            f"Train '{tno}' segment {stops[i]['station_code']}->{stops[i+1]['station_code']}: non-positive distance {seg_dist}."
                        )
                        continue
                    seg_fare = _estimate_telescopic_fare(seg_dist, cls, train_type)
                    fare_checks += 1
                    if seg_fare <= 0:
                        errors.append(
                            f"Train '{tno}' ({cls}) segment {stops[i]['station_code']}->{stops[i+1]['station_code']}: non-positive fare {seg_fare}."
                        )
            valid_trains.append(train)

    stats["train_count"] = len(train_nos)
    stats["fare_checks"] = fare_checks
    all_pivots = explicit_pivots | intermediate_pivots
    stats["pivot_station_count"] = len(all_pivots)

    if not all_pivots:
        errors.append("No valid intermediate/pivot station codes found for split-quota routing.")
    elif not all_pivots.issubset(station_codes):
        bad_pivots = sorted(all_pivots - station_codes)
        errors.append(f"Invalid pivot station codes: {bad_pivots}.")

    # 4. Demo corridors resolve to valid stations & have at least one direct or 1-hop option
    for src, dst in DEMO_CORRIDORS:
        corridor_key = f"{src}->{dst}"
        if src not in station_codes:
            errors.append(f"Demo corridor {corridor_key}: unknown source station '{src}'.")
            continue
        if dst not in station_codes:
            errors.append(f"Demo corridor {corridor_key}: unknown dest station '{dst}'.")
            continue

        direct_count = 0
        split_capable = 0
        src_hubs: set[str] = set()
        dst_hubs: set[str] = set()

        for train in valid_trains:
            idx_map = {s["station_code"]: i for i, s in enumerate(train["stops"])}
            if src in idx_map and dst in idx_map and idx_map[src] < idx_map[dst]:
                direct_count += 1
                if idx_map[dst] - idx_map[src] >= 2:
                    split_capable += 1
            if src in idx_map:
                for i in range(idx_map[src] + 1, len(train["stops"])):
                    code = train["stops"][i]["station_code"]
                    if code != dst:
                        src_hubs.add(code)
            if dst in idx_map:
                for i in range(0, idx_map[dst]):
                    code = train["stops"][i]["station_code"]
                    if code != src:
                        dst_hubs.add(code)

        transfer_hubs = sorted(src_hubs & dst_hubs)
        stats["demo_corridors"][corridor_key] = {
            "direct_trains": direct_count,
            "split_capable_trains": split_capable,
            "transfer_hub_count": len(transfer_hubs),
        }
        if direct_count == 0 and not transfer_hubs:
            errors.append(
                f"Demo corridor {corridor_key}: no direct trains or 1-hop transfer hubs found."
            )

    return errors, stats


def main() -> int:
    seed_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SEED_PATH
    errors, stats = validate_seed(seed_path)

    print(f"Corridor Seed Validator: {stats['seed_path']}")
    print(
        f"Summary: stations={stats['station_count']}, trains={stats['train_count']}, "
        f"junctions={stats['junction_count']}, pivot_candidates={stats['pivot_station_count']}, "
        f"fare_checks={stats['fare_checks']}"
    )

    if stats["demo_corridors"]:
        print("Demo corridors:")
        for label, info in stats["demo_corridors"].items():
            print(
                f"  - {label}: direct_trains={info['direct_trains']}, "
                f"split_capable={info['split_capable_trains']}, "
                f"transfer_hubs={info['transfer_hub_count']}"
            )

    if errors:
        print(f"\nFAIL ({len(errors)} violation(s)):")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("\nPASS: corridor_seed.json passed all integrity checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
