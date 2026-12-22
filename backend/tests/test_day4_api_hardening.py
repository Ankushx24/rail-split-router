"""Day 4 tests for TTL cache, observability header, external adapter stub, and hardening."""

from __future__ import annotations

import sys
import threading
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as main_module
from app.adapters.base import DataSource
from app.adapters.external_api_stub import ExternalApiAdapterStub
from app.adapters.simulator import SimulatorAdapter
from app.cache import TTLCache, make_cache_key
from app.main import app, create_adapter, response_cache

client = TestClient(app)


class _FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(autouse=True)
def _reset_cache() -> None:
    response_cache.clear()
    yield
    response_cache.clear()


def test_process_time_header_present_and_non_negative_float() -> None:
    responses = [
        client.get("/health"),
        client.get("/stations"),
        client.get(
            "/routes/search",
            params={"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "travel_class": "3A"},
        ),
        client.get(
            "/routes/simulate",
            params={"train_no": "12310", "season": "fog", "layover_min": 60, "trials": 500},
        ),
        client.get("/trains/99999"),  # 404 still includes timing header
    ]

    for resp in responses:
        assert "X-Process-Time-Ms" in resp.headers
        value = float(resp.headers["X-Process-Time-Ms"])
        assert value >= 0.0


def test_health_includes_cache_stats_without_breaking_existing_fields() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["active_adapter"] == "simulator"
    assert body["data_source"] == "simulated_corridor_seed"
    assert body["station_count"] >= 20
    assert body["train_count"] >= 30
    assert body["disclaimer"]

    cache = body["cache"]
    assert set(cache.keys()) == {"entries", "hits", "misses", "hit_rate", "ttl_sec", "max_size"}
    assert cache["entries"] == 0
    assert cache["hits"] == 0
    assert cache["misses"] == 0
    assert cache["hit_rate"] == 0.0


def test_routes_search_and_simulate_cache_hits_and_normalization() -> None:
    search_params_1 = {
        "source": "NDLS",
        "dest": "BGP",
        "date": "2026-12-25",
        "travel_class": "3A",
        "season": "fog",
    }
    search_params_2 = {
        "season": "FOG",
        "travel_class": "3a",
        "date": "2026-12-25",
        "dest": "bgp",
        "source": "ndls",
    }

    r1 = client.get("/routes/search", params=search_params_1)
    r2 = client.get("/routes/search", params=search_params_2)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json() == r2.json()

    stats_after_search = client.get("/health").json()["cache"]
    assert stats_after_search["entries"] == 1
    assert stats_after_search["misses"] == 1
    assert stats_after_search["hits"] == 1
    assert stats_after_search["hit_rate"] == pytest.approx(0.5, abs=1e-4)

    sim_params = {
        "train_no": "12310",
        "season": "fog",
        "layover_min": 60,
        "trials": 1000,
        "seed": 42,
    }
    s1 = client.get("/routes/simulate", params=sim_params)
    s2 = client.get("/routes/simulate", params=sim_params)
    assert s1.status_code == 200
    assert s2.status_code == 200
    assert s1.json() == s2.json()

    stats_after_sim = client.get("/health").json()["cache"]
    assert stats_after_sim["entries"] == 2
    assert stats_after_sim["misses"] == 2
    assert stats_after_sim["hits"] == 2
    assert stats_after_sim["hit_rate"] == pytest.approx(0.5, abs=1e-4)


def test_ttl_cache_expiry_and_oldest_eviction_deterministic() -> None:
    clock = _FakeClock(start=100.0)
    cache = TTLCache(max_size=2, ttl_sec=10.0, clock=clock)

    cache.set("k1", "v1")
    clock.advance(2.0)
    cache.set("k2", "v2")
    assert cache.get("k1") == "v1"
    assert cache.get("k2") == "v2"

    # Full cache evicts oldest-inserted entry (k1) when inserting k3.
    cache.set("k3", "v3")
    assert cache.get("k1") is None
    assert cache.get("k2") == "v2"
    assert cache.get("k3") == "v3"

    # Advance past k2 expiry (inserted at 102, expires at 112), k3 inserted at 102 still expires at 112.
    clock.advance(8.0)  # now = 110.0, k2/k3 still valid
    assert cache.get("k2") == "v2"
    clock.advance(2.0)  # now = 112.0, k2 & k3 expired
    assert cache.get("k2") is None
    assert cache.get("k3") is None

    stats = cache.stats()
    assert stats["entries"] == 0
    assert stats["ttl_sec"] == 10.0
    assert stats["max_size"] == 2
    assert stats["hits"] == 5
    assert stats["misses"] == 3
    assert stats["hit_rate"] == pytest.approx(5 / 8, abs=1e-4)

    cache.clear()
    assert cache.stats() == {
        "entries": 0,
        "hits": 0,
        "misses": 0,
        "hit_rate": 0.0,
        "ttl_sec": 10.0,
        "max_size": 2,
    }


def test_ttl_cache_disabled_and_thread_safe_and_canonical_key() -> None:
    disabled = TTLCache(max_size=10, ttl_sec=0)
    assert not disabled.enabled
    disabled.set("a", 123)
    assert disabled.get("a") is None
    assert disabled.stats()["entries"] == 0

    key_a = make_cache_key("p", b=2, a=1)
    key_b = make_cache_key("p", a=1, b=2)
    assert key_a == key_b

    cache = TTLCache(max_size=50, ttl_sec=60.0)
    errors: list[Exception] = []

    def worker(worker_id: int) -> None:
        try:
            for i in range(100):
                k = f"w{worker_id}-i{i % 20}"
                cache.set(k, i)
                _ = cache.get(k)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(idx,)) for idx in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert cache.stats()["entries"] <= 50


def test_external_api_adapter_stub_and_factory_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = ExternalApiAdapterStub()
    assert isinstance(stub, DataSource)
    assert stub.name == "external_stub"
    assert stub.data_source == "external_api_stub"
    assert "EXTERNAL_API_BASE_URL" in stub.disclaimer

    calls = [
        lambda: stub.get_stations(),
        lambda: stub.get_trains(),
        lambda: stub.get_train("12310"),
        lambda: stub.find_direct_trains("NDLS", "PNBE", date(2026, 12, 25), "3A"),
        lambda: stub.get_availability("12310", "NDLS", "PNBE", "3A", date(2026, 12, 25)),
        lambda: stub.get_delay_profile("12310", "fog"),
    ]
    for fn in calls:
        with pytest.raises(NotImplementedError) as exc_info:
            fn()
        msg = str(exc_info.value)
        assert "EXTERNAL_API_BASE_URL" in msg
        assert "EXTERNAL_API_KEY" in msg

    assert isinstance(create_adapter("simulator"), SimulatorAdapter)
    assert isinstance(create_adapter("external_stub"), ExternalApiAdapterStub)

    with pytest.raises(ValueError, match="Unsupported DATA_ADAPTER"):
        create_adapter("nonexistent_provider")

    # Verify HTTP 501 structured error when external_stub is active on FastAPI routes.
    monkeypatch.setattr(main_module, "adapter", stub)
    monkeypatch.setattr(main_module, "router_engine", main_module.RoutingEngine(stub))

    for path, params in (
        ("/health", None),
        (
            "/routes/search",
            {"source": "NDLS", "dest": "BGP", "date": "2026-12-25", "travel_class": "3A"},
        ),
        (
            "/routes/simulate",
            {"train_no": "12310", "season": "fog", "layover_min": 60, "trials": 500},
        ),
    ):
        resp = client.get(path, params=params)
        assert resp.status_code == 501
        body = resp.json()
        assert body["error"] == "adapter_not_implemented"
        assert body["adapter"] == "external_stub"
        assert "EXTERNAL_API_BASE_URL" in body["detail"]
