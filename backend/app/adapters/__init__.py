"""Pluggable data source adapters."""

from app.adapters.base import DataSource
from app.adapters.external_api_stub import ExternalApiAdapterStub
from app.adapters.simulator import SimulatorAdapter

__all__ = ["DataSource", "ExternalApiAdapterStub", "SimulatorAdapter"]
