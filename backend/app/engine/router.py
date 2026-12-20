"""Deterministic routing engine with DIRECT, SPLIT_QUOTA_SAME_TRAIN, and TRANSFER_1HOP."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from app.adapters.base import DataSource
from app.engine.delay_risk import assess_delay_risk, same_train_delay_risk
from app.models import (
    AvailabilityStatus,
    JourneyOption,
    RouteLeg,
    RouteSearchResponse,
    ScoreBreakdown,
    Season,
    SortBy,
    Train,
    TrainStop,
    TravelClass,
)
from app.utils import estimate_telescopic_fare, format_duration, format_hhmm

STATUS_RANK: dict[AvailabilityStatus, int] = {"CNF": 0, "RAC": 1, "WL": 2}
DIRECT_TIER: dict[AvailabilityStatus, int] = {"CNF": 0, "RAC": 2, "WL": 5}
PAIR_TIER: dict[tuple[AvailabilityStatus, AvailabilityStatus], int] = {
    ("CNF", "CNF"): 0,
    ("CNF", "RAC"): 1,
    ("RAC", "CNF"): 1,
    ("RAC", "RAC"): 2,
    ("CNF", "WL"): 3,
    ("WL", "CNF"): 3,
    ("RAC", "WL"): 4,
    ("WL", "RAC"): 4,
    ("WL", "WL"): 5,
}

MAX_SPLIT_PIVOTS_PER_TRAIN = 2
NIGHT_START_MIN = 23 * 60  # 1380 (23:00)
NIGHT_END_MIN = 5 * 60     # 300  (05:00)
SENIOR_MIN_LAYOVER_MIN = 60
SENIOR_MIN_INTERMEDIATE_HALT_MIN = 5


def _is_night_time(min_of_day: int) -> bool:
    """Return True when min_of_day (0-1439) falls in [23:00, 05:00)."""
    m = min_of_day % 1440
    return m >= NIGHT_START_MIN or m < NIGHT_END_MIN


@dataclass(frozen=True)
class _OutgoingLegTemplate:
    train: Train
    hub_idx: int
    dest_idx: int
    hub_stop: TrainStop
    dest_stop: TrainStop
    leg_duration_min: int


@dataclass
class _DraftJourney:
    journey_id: str
    strategy: str
    same_train: bool
    hub_station: str | None
    layover_min: int | None
    is_night_switch: bool
    hub_arrival_min_of_day: int | None
    hub_arr_is_intermediate_short_halt: bool
    hub_dep_is_intermediate_short_halt: bool
    total_duration_min: int
    total_distance_km: int
    total_fare_inr: int
    direct_fare_diff_inr: int | None
    overall_status: str
    legs: list[RouteLeg]
    delay_risk: object  # DelayRisk
    warnings: list[str]
    pivot_is_night: bool = False


class RoutingEngine:
    """Graph-based routing engine over any DataSource adapter.

    `days_of_run` convention (consistent with Day 1 `SimulatorAdapter.find_direct_trains`):
    a train is eligible to be boarded at a stop on calendar date `d` iff
    `d.strftime("%a") in train.days_of_run`.

    - For `SPLIT_QUOTA_SAME_TRAIN`, leg 1 boards on `travel_date` and stays on the same
      physical run; leg 2's availability query date shifts by
      `pivot.day_offset - source.day_offset` without re-filtering `days_of_run`.
    - For `TRANSFER_1HOP`, leg 1 boards at `source` on `travel_date` and arrives at `hub`
      on `travel_date + (hub.day_offset - source.day_offset)`. Leg 2's departure index
      covers `travel_date` and `travel_date + 1 day` (expanding automatically when a
      late leg-1 arrival plus `max_layover_min` spills across midnight into later days).
    """

    def __init__(self, adapter: DataSource) -> None:
        self._adapter = adapter

    def _build_leg(
        self,
        train: Train,
        from_idx: int,
        to_idx: int,
        boarding_date: date,
        travel_class: TravelClass,
    ) -> RouteLeg:
        dep_stop = train.stops[from_idx]
        arr_stop = train.stops[to_idx]
        dep_abs = dep_stop.day_offset * 1440 + dep_stop.departure_min
        arr_abs = arr_stop.day_offset * 1440 + arr_stop.arrival_min
        duration_min = arr_abs - dep_abs
        distance_km = arr_stop.distance_km - dep_stop.distance_km
        fare_inr = estimate_telescopic_fare(distance_km, travel_class, train.train_type)
        availability = self._adapter.get_availability(
            train.train_no,
            dep_stop.station_code,
            arr_stop.station_code,
            travel_class,
            boarding_date,
        )
        return RouteLeg(
            train_no=train.train_no,
            name=train.name,
            train_type=train.train_type,
            from_code=dep_stop.station_code,
            to_code=arr_stop.station_code,
            travel_date=boarding_date.isoformat(),
            travel_class=travel_class,
            departure_time=format_hhmm(dep_stop.departure_min),
            arrival_time=format_hhmm(arr_stop.arrival_min),
            departure_day_offset=dep_stop.day_offset,
            arrival_day_offset=arr_stop.day_offset,
            duration_min=duration_min,
            duration_label=format_duration(duration_min),
            distance_km=distance_km,
            stops_count=(to_idx - from_idx) + 1,
            fare_inr=fare_inr,
            from_halt_min=dep_stop.halt_min,
            to_halt_min=arr_stop.halt_min,
            availability=availability,
            delay_profile=train.delay_profile,
        )

    def _build_direct_and_split_candidates(
        self,
        trains: list[Train],
        source: str,
        dest: str,
        travel_date: date,
        travel_class: TravelClass,
        season: Season,
    ) -> tuple[list[_DraftJourney], int | None]:
        weekday = travel_date.strftime("%a")
        drafts: list[_DraftJourney] = []
        min_direct_fare: int | None = None

        for train in trains:
            if weekday not in train.days_of_run or travel_class not in train.classes:
                continue

            stop_index = {stop.station_code: idx for idx, stop in enumerate(train.stops)}
            if source not in stop_index or dest not in stop_index:
                continue
            src_idx = stop_index[source]
            dst_idx = stop_index[dest]
            if src_idx >= dst_idx:
                continue

            direct_leg = self._build_leg(train, src_idx, dst_idx, travel_date, travel_class)
            if min_direct_fare is None or direct_leg.fare_inr < min_direct_fare:
                min_direct_fare = direct_leg.fare_inr

            train_delay = getattr(train.delay_profile, season)
            drafts.append(
                _DraftJourney(
                    journey_id=f"DIRECT:{train.train_no}:{source}-{dest}:{travel_date.isoformat()}:{travel_class}",
                    strategy="DIRECT",
                    same_train=True,
                    hub_station=None,
                    layover_min=None,
                    is_night_switch=False,
                    hub_arrival_min_of_day=None,
                    hub_arr_is_intermediate_short_halt=False,
                    hub_dep_is_intermediate_short_halt=False,
                    total_duration_min=direct_leg.duration_min,
                    total_distance_km=direct_leg.distance_km,
                    total_fare_inr=direct_leg.fare_inr,
                    direct_fare_diff_inr=0,
                    overall_status=direct_leg.availability.status_detail,
                    legs=[direct_leg],
                    delay_risk=same_train_delay_risk(
                        season=season,
                        inbound_median_min=train_delay.median_min,
                        inbound_p90_min=train_delay.p90_min,
                        reason=f"Direct train — no transfer required ({season} arrival p90 delay {train_delay.p90_min}m)",
                    ),
                    warnings=[],
                )
            )

            # Evaluate intermediate pivot stops on the same physical train run.
            direct_tier = DIRECT_TIER[direct_leg.availability.status]
            if direct_tier == 0 or (dst_idx - src_idx) < 2:
                continue

            src_stop = train.stops[src_idx]
            split_ranked: list[tuple[tuple[int, float, int, int, str], _DraftJourney]] = []
            for pivot_idx in range(src_idx + 1, dst_idx):
                pivot_stop = train.stops[pivot_idx]
                leg1 = self._build_leg(train, src_idx, pivot_idx, travel_date, travel_class)
                pivot_date = travel_date + timedelta(days=pivot_stop.day_offset - src_stop.day_offset)
                leg2 = self._build_leg(train, pivot_idx, dst_idx, pivot_date, travel_class)

                pair_tier = PAIR_TIER[(leg1.availability.status, leg2.availability.status)]
                if pair_tier >= direct_tier:
                    continue

                total_fare = leg1.fare_inr + leg2.fare_inr
                fare_diff = total_fare - direct_leg.fare_inr
                combined_conf = (
                    leg1.availability.confirmation_probability
                    * leg2.availability.confirmation_probability
                )
                pivot_is_night = _is_night_time(pivot_stop.arrival_min) or _is_night_time(
                    pivot_stop.departure_min
                )
                warnings: list[str] = []
                if fare_diff > 0:
                    warnings.append(
                        f"Split-quota telescopic fare premium: +INR {fare_diff} vs direct {train.train_no}."
                    )
                if pivot_is_night:
                    warnings.append(
                        f"Pivot {pivot_stop.station_code} falls between 23:00 and 05:00, but passenger stays on the same train."
                    )

                split_draft = _DraftJourney(
                    journey_id=(
                        f"SPLIT:{train.train_no}:{source}-{pivot_stop.station_code}-{dest}:"
                        f"{travel_date.isoformat()}:{travel_class}"
                    ),
                    strategy="SPLIT_QUOTA_SAME_TRAIN",
                    same_train=True,
                    hub_station=pivot_stop.station_code,
                    layover_min=pivot_stop.halt_min,
                    is_night_switch=False,
                    hub_arrival_min_of_day=pivot_stop.arrival_min,
                    hub_arr_is_intermediate_short_halt=False,
                    hub_dep_is_intermediate_short_halt=False,
                    total_duration_min=direct_leg.duration_min,
                    total_distance_km=leg1.distance_km + leg2.distance_km,
                    total_fare_inr=total_fare,
                    direct_fare_diff_inr=fare_diff,
                    overall_status=f"{leg1.availability.status} + {leg2.availability.status}",
                    legs=[leg1, leg2],
                    delay_risk=same_train_delay_risk(
                        season=season,
                        inbound_median_min=train_delay.median_min,
                        inbound_p90_min=train_delay.p90_min,
                        reason=(
                            f"Same train split-quota at {pivot_stop.station_code} — passenger stays onboard "
                            f"(berth/coach change possible; {season} arrival p90 delay {train_delay.p90_min}m)"
                        ),
                    ),
                    warnings=warnings,
                    pivot_is_night=pivot_is_night,
                )
                sort_key = (
                    pair_tier,
                    -round(combined_conf, 6),
                    total_fare,
                    -pivot_stop.halt_min,
                    pivot_stop.station_code,
                )
                split_ranked.append((sort_key, split_draft))

            split_ranked.sort(key=lambda item: item[0])
            for _, split_draft in split_ranked[:MAX_SPLIT_PIVOTS_PER_TRAIN]:
                drafts.append(split_draft)

        return drafts, min_direct_fare

    def _build_transfer_candidates(
        self,
        trains: list[Train],
        source: str,
        dest: str,
        travel_date: date,
        travel_class: TravelClass,
        season: Season,
        min_layover_min: int,
        max_layover_min: int,
        min_direct_fare: int | None,
    ) -> list[_DraftJourney]:
        weekday = travel_date.strftime("%a")

        # Pre-index all candidate leg-2 templates ending at `dest` keyed by boarding hub.
        # Day-level eligibility is expanded dynamically below over [travel_date, travel_date + N]
        # to cover overnight leg-1 arrivals and midnight layover rollovers cleanly.
        outgoing_to_dest_by_hub: dict[str, list[_OutgoingLegTemplate]] = {}
        for train in trains:
            if travel_class not in train.classes:
                continue
            stop_index = {stop.station_code: idx for idx, stop in enumerate(train.stops)}
            if dest not in stop_index:
                continue
            dst_idx = stop_index[dest]
            dst_stop = train.stops[dst_idx]
            dst_abs = dst_stop.day_offset * 1440 + dst_stop.arrival_min
            for hub_idx in range(dst_idx):
                hub_stop = train.stops[hub_idx]
                hub_code = hub_stop.station_code
                if hub_code in {source, dest}:
                    continue
                hub_abs = hub_stop.day_offset * 1440 + hub_stop.departure_min
                outgoing_to_dest_by_hub.setdefault(hub_code, []).append(
                    _OutgoingLegTemplate(
                        train=train,
                        hub_idx=hub_idx,
                        dest_idx=dst_idx,
                        hub_stop=hub_stop,
                        dest_stop=dst_stop,
                        leg_duration_min=dst_abs - hub_abs,
                    )
                )

        # Build time-expanded departure lookup by (hub_code, calendar_date) once we know
        # how many days ahead leg-1 arrivals + max_layover_min can span (minimum 2 days:
        # travel_date and travel_date + 1 day).
        departures_by_hub_day: dict[tuple[str, date], list[_OutgoingLegTemplate]] = {}
        indexed_dates: set[date] = set()

        def _ensure_date_indexed(d: date) -> None:
            if d in indexed_dates:
                return
            d_weekday = d.strftime("%a")
            for hub_code, templates in outgoing_to_dest_by_hub.items():
                running = [tpl for tpl in templates if d_weekday in tpl.train.days_of_run]
                if running:
                    departures_by_hub_day[(hub_code, d)] = running
            indexed_dates.add(d)

        _ensure_date_indexed(travel_date)
        _ensure_date_indexed(travel_date + timedelta(days=1))

        # Deduplicate (train1, hub, train2) keeping the shortest valid layover.
        best_by_key: dict[tuple[str, str, str], _DraftJourney] = {}

        for train1 in trains:
            if weekday not in train1.days_of_run or travel_class not in train1.classes:
                continue
            stop_index1 = {stop.station_code: idx for idx, stop in enumerate(train1.stops)}
            if source not in stop_index1:
                continue
            src_idx1 = stop_index1[source]
            src_stop1 = train1.stops[src_idx1]
            dep1_abs = src_stop1.departure_min  # anchored at travel_date 00:00

            for hub_idx1 in range(src_idx1 + 1, len(train1.stops)):
                hub_stop1 = train1.stops[hub_idx1]
                hub_code = hub_stop1.station_code
                if hub_code == dest or hub_code not in outgoing_to_dest_by_hub:
                    continue

                arr1_day_delta = hub_stop1.day_offset - src_stop1.day_offset
                arr1_abs = arr1_day_delta * 1440 + hub_stop1.arrival_min
                earliest_dep2_abs = arr1_abs + min_layover_min
                latest_dep2_abs = arr1_abs + max_layover_min
                first_day_offset = earliest_dep2_abs // 1440
                last_day_offset = latest_dep2_abs // 1440

                for day_off in range(first_day_offset, last_day_offset + 1):
                    d2 = travel_date + timedelta(days=day_off)
                    _ensure_date_indexed(d2)
                    for tpl in departures_by_hub_day.get((hub_code, d2), ()):
                        train2 = tpl.train
                        if train2.train_no == train1.train_no:
                            continue

                        dep2_abs = day_off * 1440 + tpl.hub_stop.departure_min
                        layover_min = dep2_abs - arr1_abs
                        if layover_min < min_layover_min or layover_min > max_layover_min:
                            continue

                        dedup_key = (train1.train_no, hub_code, train2.train_no)
                        existing = best_by_key.get(dedup_key)
                        if existing is not None and (
                            existing.layover_min is not None and existing.layover_min <= layover_min
                        ):
                            continue

                        leg1 = self._build_leg(train1, src_idx1, hub_idx1, travel_date, travel_class)
                        leg2 = self._build_leg(train2, tpl.hub_idx, tpl.dest_idx, d2, travel_class)

                        arr2_abs = dep2_abs + tpl.leg_duration_min
                        total_duration_min = arr2_abs - dep1_abs
                        total_fare = leg1.fare_inr + leg2.fare_inr
                        fare_diff = (
                            total_fare - min_direct_fare if min_direct_fare is not None else None
                        )

                        inbound_delay = getattr(train1.delay_profile, season)
                        risk = assess_delay_risk(
                            median_min=inbound_delay.median_min,
                            p90_min=inbound_delay.p90_min,
                            layover_min=layover_min,
                            season=season,
                        )
                        is_night = _is_night_time(hub_stop1.arrival_min) or _is_night_time(
                            tpl.hub_stop.departure_min
                        )
                        # Only penalize short halts at *intermediate* stops; a train terminating
                        # or originating at the hub has halt_min == 0 with full platform dwell.
                        hub_arr_short_halt = (
                            hub_idx1 < len(train1.stops) - 1
                            and hub_stop1.halt_min < SENIOR_MIN_INTERMEDIATE_HALT_MIN
                        )
                        hub_dep_short_halt = (
                            tpl.hub_idx > 0
                            and tpl.hub_stop.halt_min < SENIOR_MIN_INTERMEDIATE_HALT_MIN
                        )

                        warnings: list[str] = []
                        if risk.risk_tier == "HIGH":
                            warnings.append(
                                f"High missed-connection risk ({risk.miss_probability * 100:.1f}%) in {season} season."
                            )
                        if is_night:
                            warnings.append(
                                f"Night-time transfer at {hub_code} between 23:00 and 05:00."
                            )

                        best_by_key[dedup_key] = _DraftJourney(
                            journey_id=(
                                f"XFER:{train1.train_no}-{hub_code}-{train2.train_no}:"
                                f"{travel_date.isoformat()}:{d2.isoformat()}:{travel_class}"
                            ),
                            strategy="TRANSFER_1HOP",
                            same_train=False,
                            hub_station=hub_code,
                            layover_min=layover_min,
                            is_night_switch=is_night,
                            hub_arrival_min_of_day=hub_stop1.arrival_min,
                            hub_arr_is_intermediate_short_halt=hub_arr_short_halt,
                            hub_dep_is_intermediate_short_halt=hub_dep_short_halt,
                            total_duration_min=total_duration_min,
                            total_distance_km=leg1.distance_km + leg2.distance_km,
                            total_fare_inr=total_fare,
                            direct_fare_diff_inr=fare_diff,
                            overall_status=f"{leg1.availability.status} + {leg2.availability.status}",
                            legs=[leg1, leg2],
                            delay_risk=risk,
                            warnings=warnings,
                        )

        return list(best_by_key.values())

    def _score_and_materialize(
        self,
        drafts: list[_DraftJourney],
        sort_by: SortBy,
    ) -> list[JourneyOption]:
        if not drafts:
            return []

        min_dur = min(d.total_duration_min for d in drafts)
        max_dur = max(d.total_duration_min for d in drafts)
        min_fare = min(d.total_fare_inr for d in drafts)
        max_fare = max(d.total_fare_inr for d in drafts)

        options: list[JourneyOption] = []
        for d in drafts:
            avg_conf = sum(leg.availability.confirmation_probability for leg in d.legs) / len(d.legs)
            worst_rank = max(STATUS_RANK[leg.availability.status] for leg in d.legs)
            status_bonus = 6.0 if worst_rank == 0 else (2.0 if worst_rank == 1 else 0.0)
            availability_score = round(min(35.0, max(0.0, avg_conf * 29.0 + status_bonus)), 2)

            if max_dur == min_dur:
                duration_score = 25.0
            else:
                duration_score = round(
                    25.0 * (1.0 - (d.total_duration_min - min_dur) / (max_dur - min_dur)),
                    2,
                )

            if max_fare == min_fare:
                fare_score = 20.0
            else:
                fare_score = round(
                    20.0 * (1.0 - (d.total_fare_inr - min_fare) / (max_fare - min_fare)),
                    2,
                )

            miss_prob = d.delay_risk.miss_probability  # type: ignore[attr-defined]
            reliability_score = round(20.0 * (1.0 - miss_prob), 2)

            if d.strategy == "DIRECT":
                transfer_penalty = 0.0
            elif d.strategy == "SPLIT_QUOTA_SAME_TRAIN":
                transfer_penalty = -2.0
            else:
                transfer_penalty = -8.0 - (3.0 if d.is_night_switch else 0.0)

            raw_score = (
                availability_score
                + duration_score
                + fare_score
                + reliability_score
                + transfer_penalty
            )
            score = round(min(100.0, max(0.0, raw_score)), 2)

            options.append(
                JourneyOption(
                    journey_id=d.journey_id,
                    strategy=d.strategy,  # type: ignore[arg-type]
                    same_train=d.same_train,
                    hub_station=d.hub_station,
                    layover_min=d.layover_min,
                    is_night_switch=d.is_night_switch,
                    total_duration_min=d.total_duration_min,
                    total_duration_label=format_duration(d.total_duration_min),
                    total_distance_km=d.total_distance_km,
                    total_fare_inr=d.total_fare_inr,
                    direct_fare_diff_inr=d.direct_fare_diff_inr,
                    overall_status=d.overall_status,
                    legs=d.legs,
                    delay_risk=d.delay_risk,  # type: ignore[arg-type]
                    score=score,
                    score_breakdown=ScoreBreakdown(
                        availability_score=availability_score,
                        duration_score=duration_score,
                        fare_score=fare_score,
                        reliability_score=reliability_score,
                        transfer_penalty=transfer_penalty,
                    ),
                    warnings=d.warnings,
                )
            )

        if sort_by == "fastest":
            options.sort(
                key=lambda o: (
                    o.total_duration_min,
                    o.delay_risk.miss_probability,
                    o.total_fare_inr,
                    o.journey_id,
                )
            )
        elif sort_by == "cheapest":
            options.sort(
                key=lambda o: (
                    o.total_fare_inr,
                    o.total_duration_min,
                    o.delay_risk.miss_probability,
                    o.journey_id,
                )
            )
        elif sort_by == "safest":
            options.sort(
                key=lambda o: (
                    o.delay_risk.miss_probability,
                    -o.score_breakdown.availability_score,
                    o.total_duration_min,
                    o.journey_id,
                )
            )
        else:  # recommended
            options.sort(
                key=lambda o: (
                    -o.score,
                    o.total_duration_min,
                    o.total_fare_inr,
                    o.journey_id,
                )
            )

        return options

    def search(
        self,
        source: str,
        dest: str,
        travel_date: date,
        travel_class: TravelClass = "3A",
        season: Season = "normal",
        min_layover_min: int = 30,
        max_layover_min: int = 360,
        avoid_night_switch: bool = False,
        senior_friendly: bool = False,
        confirmed_only: bool = False,
        sort_by: SortBy = "recommended",
        limit: int = 15,
    ) -> RouteSearchResponse:
        src = source.strip().upper()
        dst = dest.strip().upper()
        trains = self._adapter.get_trains()

        direct_and_split, min_direct_fare = self._build_direct_and_split_candidates(
            trains=trains,
            source=src,
            dest=dst,
            travel_date=travel_date,
            travel_class=travel_class,
            season=season,
        )
        transfers = self._build_transfer_candidates(
            trains=trains,
            source=src,
            dest=dst,
            travel_date=travel_date,
            travel_class=travel_class,
            season=season,
            min_layover_min=min_layover_min,
            max_layover_min=max_layover_min,
            min_direct_fare=min_direct_fare,
        )

        candidates = direct_and_split + transfers
        total_candidates = len(candidates)

        filtered_out_counts: dict[str, int] = {
            "avoid_night_switch": 0,
            "senior_friendly": 0,
            "confirmed_only": 0,
        }
        response_warnings: list[str] = []

        kept: list[_DraftJourney] = []
        retained_night_same_train = False

        for cand in candidates:
            if avoid_night_switch and cand.strategy == "TRANSFER_1HOP" and cand.is_night_switch:
                filtered_out_counts["avoid_night_switch"] += 1
                continue

            if senior_friendly and cand.strategy == "TRANSFER_1HOP":
                risk_tier = cand.delay_risk.risk_tier  # type: ignore[attr-defined]
                too_short_layover = (
                    cand.layover_min is None or cand.layover_min < SENIOR_MIN_LAYOVER_MIN
                )
                if (
                    too_short_layover
                    or cand.hub_arr_is_intermediate_short_halt
                    or cand.hub_dep_is_intermediate_short_halt
                    or risk_tier == "HIGH"
                ):
                    filtered_out_counts["senior_friendly"] += 1
                    continue

            if confirmed_only and any(leg.availability.status != "CNF" for leg in cand.legs):
                filtered_out_counts["confirmed_only"] += 1
                continue

            if (
                avoid_night_switch
                and cand.strategy == "SPLIT_QUOTA_SAME_TRAIN"
                and cand.pivot_is_night
            ):
                retained_night_same_train = True

            kept.append(cand)

        if retained_night_same_train:
            response_warnings.append(
                "Some same-train split-quota options have a night-time pivot (23:00-05:00); "
                "retained because the passenger stays on the same train."
            )

        ranked_all = self._score_and_materialize(kept, sort_by=sort_by)
        limited = ranked_all[:limit]

        strategy_counts: dict[str, int] = {
            "DIRECT": 0,
            "SPLIT_QUOTA_SAME_TRAIN": 0,
            "TRANSFER_1HOP": 0,
        }
        for opt in limited:
            strategy_counts[opt.strategy] += 1

        return RouteSearchResponse(
            source=src,
            dest=dst,
            date=travel_date.isoformat(),
            travel_class=travel_class,
            season=season,
            sort_by=sort_by,
            min_layover_min=min_layover_min,
            max_layover_min=max_layover_min,
            avoid_night_switch=avoid_night_switch,
            senior_friendly=senior_friendly,
            confirmed_only=confirmed_only,
            count=len(limited),
            total_candidates=total_candidates,
            strategy_counts=strategy_counts,
            filtered_out_counts=filtered_out_counts,
            warnings=response_warnings,
            data_source=self._adapter.data_source,
            disclaimer=self._adapter.disclaimer,
            results=limited,
        )
