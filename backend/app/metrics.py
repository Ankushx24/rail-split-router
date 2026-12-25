"""Pure-stdlib thread-safe Prometheus exposition metrics registry."""

from __future__ import annotations

import threading
from collections.abc import Mapping


_ROUTE_GROUP_MAP: dict[str, str] = {
    "/health": "health",
    "/metrics": "metrics",
    "/routes/search": "search",
    "/routes/simulate": "simulate",
    "/corridor/overview": "overview",
    "/stations": "stations",
}


def classify_route_group(path: str) -> str:
    """Map an HTTP request path to a strictly bounded, low-cardinality label."""
    normalized = path.rstrip("/") or "/"
    return _ROUTE_GROUP_MAP.get(normalized, "other")


def classify_status_class(status_code: int) -> str:
    """Map an HTTP status code to a coarse bounded class (2xx, 4xx, 5xx, etc.)."""
    if 100 <= status_code <= 599:
        return f"{status_code // 100}xx"
    return "other"


class MetricsRegistry:
    """Thread-safe aggregate-only metrics store (no PII, IPs, or query labels)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str], int] = {}
        self._duration_ms_sum: float = 0.0
        self._duration_ms_count: int = 0

    def record_request(self, path: str, status_code: int, duration_ms: float) -> None:
        """Record a completed HTTP request with bounded labels."""
        route_group = classify_route_group(path)
        status_class = classify_status_class(status_code)
        safe_duration = max(0.0, float(duration_ms))

        with self._lock:
            key = (route_group, status_class)
            self._requests[key] = self._requests.get(key, 0) + 1
            self._duration_ms_sum += safe_duration
            self._duration_ms_count += 1

    def reset(self) -> None:
        """Reset all in-memory counters (intended for tests)."""
        with self._lock:
            self._requests.clear()
            self._duration_ms_sum = 0.0
            self._duration_ms_count = 0

    def render_prometheus(self, cache_stats: Mapping[str, int | float]) -> str:
        """Render all metrics in Prometheus text exposition format (v0.0.4)."""
        with self._lock:
            request_items = sorted(self._requests.items())
            duration_sum = self._duration_ms_sum
            duration_count = self._duration_ms_count

        cache_hits = int(cache_stats.get("hits", 0))
        cache_misses = int(cache_stats.get("misses", 0))
        cache_entries = int(cache_stats.get("entries", 0))

        lines = [
            "# HELP rail_router_http_requests_total Total HTTP requests by bounded route group and status class.",
            "# TYPE rail_router_http_requests_total counter",
        ]
        for (route_group, status_class), count in request_items:
            lines.append(
                f'rail_router_http_requests_total{{route_group="{route_group}",status_class="{status_class}"}} {count}'
            )

        lines.extend(
            [
                "# HELP rail_router_request_duration_ms_sum Cumulative HTTP request duration in milliseconds.",
                "# TYPE rail_router_request_duration_ms_sum counter",
                f"rail_router_request_duration_ms_sum {duration_sum:.2f}",
                "# HELP rail_router_request_duration_ms_count Total number of timed HTTP requests.",
                "# TYPE rail_router_request_duration_ms_count counter",
                f"rail_router_request_duration_ms_count {duration_count}",
                "# HELP rail_router_cache_hits_total Total TTL cache hits.",
                "# TYPE rail_router_cache_hits_total counter",
                f"rail_router_cache_hits_total {cache_hits}",
                "# HELP rail_router_cache_misses_total Total TTL cache misses.",
                "# TYPE rail_router_cache_misses_total counter",
                f"rail_router_cache_misses_total {cache_misses}",
                "# HELP rail_router_cache_entries Current number of live entries in the TTL cache.",
                "# TYPE rail_router_cache_entries gauge",
                f"rail_router_cache_entries {cache_entries}",
            ]
        )
        return "\n".join(lines) + "\n"
