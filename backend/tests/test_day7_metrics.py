"""Day 7 tests for pure-stdlib Prometheus /metrics endpoint and privacy bounds."""

from __future__ import annotations

import re
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app, metrics_registry, response_cache
from app.metrics import MetricsRegistry, classify_route_group, classify_status_class

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_observability() -> None:
    response_cache.clear()
    metrics_registry.reset()
    yield
    response_cache.clear()
    metrics_registry.reset()


def _parse_metrics_text(body: str) -> dict[str, list[tuple[dict[str, str], float]]]:
    parsed: dict[str, list[tuple[dict[str, str], float]]] = {}
    sample_re = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+([0-9.eE+-]+)$')
    label_re = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="([^"]*)"')
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = sample_re.match(line)
        assert match is not None, f"Invalid Prometheus metric line: {raw_line}"
        name, raw_labels, raw_val = match.groups()
        labels = dict(label_re.findall(raw_labels or ""))
        parsed.setdefault(name, []).append((labels, float(raw_val)))
    return parsed


def _get_metric_value(
    parsed: dict[str, list[tuple[dict[str, str], float]]],
    name: str,
    **expected_labels: str,
) -> float:
    for labels, val in parsed.get(name, []):
        if labels == expected_labels:
            return val
    return 0.0


def test_metrics_endpoint_format_and_headers() -> None:
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    assert "version=0.0.4" in resp.headers["content-type"]
    assert "X-Process-Time-Ms" in resp.headers

    body = resp.text
    assert "# TYPE rail_router_http_requests_total counter" in body
    assert "# TYPE rail_router_request_duration_ms_sum counter" in body
    assert "# TYPE rail_router_request_duration_ms_count counter" in body
    assert "# TYPE rail_router_cache_hits_total counter" in body
    assert "# TYPE rail_router_cache_misses_total counter" in body
    assert "# TYPE rail_router_cache_entries gauge" in body
    _parse_metrics_text(body)


def test_metrics_increment_and_match_health_cache_stats() -> None:
    search_params = {
        "source": "NDLS",
        "dest": "BGP",
        "date": "2026-12-25",
        "travel_class": "3A",
        "season": "fog",
    }
    sim_params = {
        "train_no": "12310",
        "season": "fog",
        "layover_min": 60,
        "trials": 500,
        "seed": 42,
    }

    assert client.get("/routes/search", params=search_params).status_code == 200  # miss
    assert client.get("/routes/search", params=search_params).status_code == 200  # hit
    assert client.get("/routes/simulate", params=sim_params).status_code == 200  # miss
    assert client.get("/corridor/overview").status_code == 200
    assert client.get("/stations", params={"q": "PNBE"}).status_code == 200
    assert client.get("/trains/99999").status_code == 404

    health_cache = client.get("/health").json()["cache"]
    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    parsed = _parse_metrics_text(metrics_resp.text)

    assert _get_metric_value(
        parsed, "rail_router_http_requests_total", route_group="search", status_class="2xx"
    ) == 2
    assert _get_metric_value(
        parsed, "rail_router_http_requests_total", route_group="simulate", status_class="2xx"
    ) == 1
    assert _get_metric_value(
        parsed, "rail_router_http_requests_total", route_group="overview", status_class="2xx"
    ) == 1
    assert _get_metric_value(
        parsed, "rail_router_http_requests_total", route_group="stations", status_class="2xx"
    ) == 1
    assert _get_metric_value(
        parsed, "rail_router_http_requests_total", route_group="health", status_class="2xx"
    ) == 1
    assert _get_metric_value(
        parsed, "rail_router_http_requests_total", route_group="other", status_class="4xx"
    ) == 1

    # Duration count covers all 7 prior requests (current /metrics is recorded after rendering).
    assert _get_metric_value(parsed, "rail_router_request_duration_ms_count") == 7
    assert _get_metric_value(parsed, "rail_router_request_duration_ms_sum") >= 0.0

    # Cache counters & gauge match /health snapshot exactly.
    assert _get_metric_value(parsed, "rail_router_cache_hits_total") == health_cache["hits"]
    assert _get_metric_value(parsed, "rail_router_cache_misses_total") == health_cache["misses"]
    assert _get_metric_value(parsed, "rail_router_cache_entries") == health_cache["entries"]

    # Ensure zero query parameters, station codes, train numbers, or IPs leak into labels.
    body = metrics_resp.text
    for forbidden in ("NDLS", "BGP", "PNBE", "12310", "2026-12-25", "99999", "testclient"):
        assert forbidden not in body

    allowed_groups = {"health", "search", "simulate", "overview", "stations", "metrics", "other"}
    allowed_statuses = {"2xx", "3xx", "4xx", "5xx"}
    for labels, _ in parsed["rail_router_http_requests_total"]:
        assert set(labels.keys()) == {"route_group", "status_class"}
        assert labels["route_group"] in allowed_groups
        assert labels["status_class"] in allowed_statuses


def test_metrics_classifiers_and_thread_safety() -> None:
    assert classify_route_group("/health") == "health"
    assert classify_route_group("/health/") == "health"
    assert classify_route_group("/routes/search") == "search"
    assert classify_route_group("/routes/simulate") == "simulate"
    assert classify_route_group("/corridor/overview") == "overview"
    assert classify_route_group("/stations") == "stations"
    assert classify_route_group("/metrics") == "metrics"
    assert classify_route_group("/trains/12310") == "other"
    assert classify_route_group("/unknown/path") == "other"

    assert classify_status_class(200) == "2xx"
    assert classify_status_class(404) == "4xx"
    assert classify_status_class(501) == "5xx"
    assert classify_status_class(999) == "other"

    reg = MetricsRegistry()
    errors: list[Exception] = []

    def worker() -> None:
        try:
            for _ in range(100):
                reg.record_request("/routes/search", 200, 1.5)
                _ = reg.render_prometheus({"hits": 1, "misses": 2, "entries": 1})
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    parsed = _parse_metrics_text(reg.render_prometheus({"hits": 0, "misses": 0, "entries": 0}))
    assert _get_metric_value(parsed, "rail_router_request_duration_ms_count") == 600
    assert _get_metric_value(
        parsed, "rail_router_http_requests_total", route_group="search", status_class="2xx"
    ) == 600
