"""Abstract DataSource interface for swappable rail data providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date

from app.models import (
    AvailabilitySnapshot,
    DelayMetrics,
    DirectTrainResult,
    Station,
    Train,
)


class DataSource(ABC):
    """Contract implemented by simulated and future live rail data adapters."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Short adapter identifier (e.g., 'simulator')."""

    @property
    @abstractmethod
    def data_source(self) -> str:
        """Dataset provenance identifier."""

    @property
    @abstractmethod
    def disclaimer(self) -> str:
        """Human-readable disclaimer describing data origin and limits."""

    @abstractmethod
    def get_stations(self) -> list[Station]:
        """Return all stations known to the adapter."""

    @abstractmethod
    def get_trains(self) -> list[Train]:
        """Return all trains with full stop lists and delay profiles."""

    @abstractmethod
    def get_train(self, train_no: str) -> Train | None:
        """Return a single train by train number, or None if not found."""

    @abstractmethod
    def find_direct_trains(
        self,
        source: str,
        dest: str,
        travel_date: date,
        travel_class: str = "3A",
    ) -> list[DirectTrainResult]:
        """Find direct trains operating source -> dest on travel_date."""

    @abstractmethod
    def get_availability(
        self,
        train_no: str,
        from_code: str,
        to_code: str,
        travel_class: str,
        travel_date: date,
    ) -> AvailabilitySnapshot:
        """Return availability snapshot for a train segment, class, and date."""

    @abstractmethod
    def get_delay_profile(self, train_no: str, season: str = "normal") -> DelayMetrics:
        """Return delay summary (median and p90 minutes) for a train and season."""
