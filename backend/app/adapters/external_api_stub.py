"""Stub adapter documenting the contract for a future licensed live railway API."""

from __future__ import annotations

import os
from datetime import date

from app.adapters.base import DataSource
from app.models import (
    AvailabilitySnapshot,
    DelayMetrics,
    DirectTrainResult,
    Station,
    Train,
)


class ExternalApiAdapterStub(DataSource):
    """Unconfigured placeholder showing how to plug in a licensed/live rail data provider.

    Required environment variables when implementing a real provider:
    - `EXTERNAL_API_BASE_URL`: Provider HTTPS base URL (e.g., licensed rail schedule/availability API).
    - `EXTERNAL_API_KEY`: Provider API key/token sent via request headers (never commit secrets).
    - `EXTERNAL_API_TIMEOUT_SEC` (optional, default `10.0`): Per-request HTTP timeout in seconds.

    Operational notes for live implementations:
    - Enforce client-side rate limiting and exponential backoff on HTTP 429 / 5xx responses.
    - Cache timetable responses aggressively (hours/days) and availability snapshots briefly
      (30-120s) to stay inside provider quotas.
    - Map upstream JSON payloads strictly onto the Pydantic models in `app.models`
      (`Station`, `Train`, `DirectTrainResult`, `AvailabilitySnapshot`, `DelayMetrics`).
    - Do NOT scrape IRCTC or commit real credentials.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float | None = None,
    ) -> None:
        self._base_url = (
            base_url if base_url is not None else os.getenv("EXTERNAL_API_BASE_URL", "").strip()
        )
        self._api_key = (
            api_key if api_key is not None else os.getenv("EXTERNAL_API_KEY", "").strip()
        )
        raw_timeout = (
            str(timeout_sec)
            if timeout_sec is not None
            else os.getenv("EXTERNAL_API_TIMEOUT_SEC", "10.0")
        )
        self._timeout_sec = float(raw_timeout)

    @property
    def name(self) -> str:
        return "external_stub"

    @property
    def data_source(self) -> str:
        return "external_api_stub"

    @property
    def disclaimer(self) -> str:
        return (
            "ExternalApiAdapterStub is a placeholder contract for a licensed/live railway API. "
            "No live upstream calls are implemented; configure EXTERNAL_API_BASE_URL and "
            "EXTERNAL_API_KEY in a real adapter subclass or switch DATA_ADAPTER=simulator."
        )

    def _not_implemented(self, method: str, target_model: str, mapping_notes: str) -> NotImplementedError:
        env_status = (
            f"EXTERNAL_API_BASE_URL={'set' if self._base_url else 'missing'}, "
            f"EXTERNAL_API_KEY={'set' if self._api_key else 'missing'}, "
            f"EXTERNAL_API_TIMEOUT_SEC={self._timeout_sec}"
        )
        return NotImplementedError(
            f"ExternalApiAdapterStub.{method}() is not implemented. "
            f"Configure env vars ({env_status}), apply rate-limit/timeout guards "
            f"(retry with backoff on HTTP 429), and map the upstream response onto "
            f"`{target_model}` ({mapping_notes}). "
            "Use DATA_ADAPTER=simulator for the local deterministic dataset."
        )

    def get_stations(self) -> list[Station]:
        raise self._not_implemented(
            "get_stations",
            "list[Station]",
            "map station code, name, state, zone, branch, is_junction, km_marker",
        )

    def get_trains(self) -> list[Train]:
        raise self._not_implemented(
            "get_trains",
            "list[Train]",
            "map train metadata, days_of_run, classes, ordered stops with day_offset, and delay_profile",
        )

    def get_train(self, train_no: str) -> Train | None:
        raise self._not_implemented(
            "get_train",
            "Train | None",
            f"fetch timetable for train_no='{train_no}' and return None on upstream 404",
        )

    def find_direct_trains(
        self,
        source: str,
        dest: str,
        travel_date: date,
        travel_class: str = "3A",
    ) -> list[DirectTrainResult]:
        raise self._not_implemented(
            "find_direct_trains",
            "list[DirectTrainResult]",
            f"query {source}->{dest} on {travel_date.isoformat()} ({travel_class}) and normalize fares/durations",
        )

    def get_availability(
        self,
        train_no: str,
        from_code: str,
        to_code: str,
        travel_class: str,
        travel_date: date,
    ) -> AvailabilitySnapshot:
        raise self._not_implemented(
            "get_availability",
            "AvailabilitySnapshot",
            (
                f"query seat status for {train_no} {from_code}->{to_code} "
                f"{travel_class} on {travel_date.isoformat()}, normalize CNF/RAC/WL + quota, "
                "and set simulated=False"
            ),
        )

    def get_delay_profile(self, train_no: str, season: str = "normal") -> DelayMetrics:
        raise self._not_implemented(
            "get_delay_profile",
            "DelayMetrics",
            f"map historical delay stats for {train_no} ({season}) to median_min and p90_min",
        )
