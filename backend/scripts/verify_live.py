"""Live deployment verifier for the Train Split-Quota & Delay-Aware Routing Engine.

Pure Python stdlib script (no extra dependencies) that verifies a deployed API endpoint
with a 60-second request timeout to tolerate sleeping free-tier cold starts.

Usage:
    python3 backend/scripts/verify_live.py --api https://<your-api-url>
    python3 backend/scripts/verify_live.py --api https://<your-api-url> --origin https://<your-frontend-url>
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

REQUEST_TIMEOUT_SEC = 60.0
DEFAULT_DATE = "2026-12-25"
EXPECTED_CACHE_KEYS = {"entries", "hits", "misses", "hit_rate", "ttl_sec", "max_size"}


def _normalize_url(url: str, flag_name: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            f"Invalid {flag_name} URL '{url}'. Expected a full URL starting with https:// or http://."
        )
    return cleaned


def _get_json(
    base_url: str,
    path: str,
    params: dict[str, Any] | None = None,
    origin: str | None = None,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    url = f"{base_url}{path}"
    if params:
        query = urllib.parse.urlencode(params)
        url = f"{url}?{query}"

    headers = {"Accept": "application/json"}
    if origin:
        headers["Origin"] = origin

    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
            status = resp.getcode()
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body_preview = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(
            f"GET {url} returned HTTP {exc.code} {exc.reason}. Response: {body_preview}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Failed to reach {url}: {exc.reason}. "
            "Check that the service is deployed, DNS resolves, and cold-start finished within 60s."
        ) from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"GET {url} did not return valid JSON: {exc}. Body preview: {raw[:200]}"
        ) from exc

    if not isinstance(payload, dict):
        raise RuntimeError(f"GET {url} returned JSON type {type(payload).__name__}, expected object.")
    return status, resp_headers, payload


def _assert_process_time(headers: dict[str, str], label: str) -> float:
    raw = headers.get("x-process-time-ms")
    if raw is None:
        raise RuntimeError(f"{label}: missing X-Process-Time-Ms response header.")
    try:
        ms = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{label}: invalid X-Process-Time-Ms value '{raw}'.") from exc
    if ms < 0.0:
        raise RuntimeError(f"{label}: negative X-Process-Time-Ms value ({ms}).")
    return ms


def verify_live(api_url: str, origin_url: str | None = None) -> None:
    checks_passed = 0

    # 1. GET /health
    status, headers, health = _get_json(api_url, "/health", origin=origin_url)
    if status != 200:
        raise RuntimeError(f"GET /health returned HTTP {status}, expected 200.")
    cache = health.get("cache")
    if not isinstance(cache, dict) or not EXPECTED_CACHE_KEYS.issubset(cache.keys()):
        raise RuntimeError(
            f"GET /health missing expected cache stats keys {sorted(EXPECTED_CACHE_KEYS)}. "
            f"Got: {cache!r}"
        )
    if health.get("status") != "ok":
        raise RuntimeError(f"GET /health returned unexpected status={health.get('status')!r}.")
    print(
        f"[PASS] GET /health -> status=ok, adapter={health.get('active_adapter')}, "
        f"cache_entries={cache['entries']}, hits={cache['hits']}, misses={cache['misses']}"
    )
    checks_passed += 1

    # 2. Optional CORS verification
    if origin_url is not None:
        acao = headers.get("access-control-allow-origin")
        if acao != origin_url:
            raise RuntimeError(
                f"CORS mismatch on GET /health for Origin '{origin_url}': "
                f"Access-Control-Allow-Origin={acao!r}. "
                "Set CORS_ORIGINS on the backend service to include this exact frontend origin."
            )
        print(f"[PASS] CORS header -> Access-Control-Allow-Origin={acao}")
        checks_passed += 1

    # 3. GET /corridor/overview
    status, _headers, overview = _get_json(api_url, "/corridor/overview", origin=origin_url)
    if status != 200:
        raise RuntimeError(f"GET /corridor/overview returned HTTP {status}, expected 200.")
    station_count = overview.get("station_count", 0)
    train_count = overview.get("train_count", 0)
    demo_corridors = overview.get("demo_corridors") or []
    if station_count <= 0 or train_count <= 0 or len(demo_corridors) == 0:
        raise RuntimeError(
            "GET /corridor/overview returned empty counts: "
            f"station_count={station_count}, train_count={train_count}, "
            f"demo_corridors={len(demo_corridors)}."
        )
    print(
        f"[PASS] GET /corridor/overview -> stations={station_count}, "
        f"trains={train_count}, demo_corridors={len(demo_corridors)}"
    )
    checks_passed += 1

    # 4. GET /routes/search (NDLS -> BGP, fog) + cache hit increment check
    search_params = {
        "source": "NDLS",
        "dest": "BGP",
        "date": DEFAULT_DATE,
        "travel_class": "3A",
        "season": "fog",
    }
    status1, headers1, body1 = _get_json(
        api_url, "/routes/search", params=search_params, origin=origin_url
    )
    if status1 != 200:
        raise RuntimeError(f"GET /routes/search returned HTTP {status1}, expected 200.")
    ms1 = _assert_process_time(headers1, "GET /routes/search (first)")
    if body1.get("count", 0) <= 0:
        raise RuntimeError("GET /routes/search (NDLS -> BGP, fog) returned zero journeys.")

    _, _, health_mid = _get_json(api_url, "/health", origin=origin_url)
    hits_before = health_mid["cache"]["hits"]

    status2, headers2, body2 = _get_json(
        api_url, "/routes/search", params=search_params, origin=origin_url
    )
    if status2 != 200:
        raise RuntimeError(f"GET /routes/search (repeat) returned HTTP {status2}, expected 200.")
    ms2 = _assert_process_time(headers2, "GET /routes/search (repeat)")
    if body2.get("count") != body1.get("count"):
        raise RuntimeError(
            f"Repeat GET /routes/search returned inconsistent count: {body1.get('count')} vs {body2.get('count')}."
        )

    _, _, health_after = _get_json(api_url, "/health", origin=origin_url)
    hits_after = health_after["cache"]["hits"]
    if hits_after <= hits_before:
        raise RuntimeError(
            f"Expected cache hits to increment after repeat /routes/search, "
            f"but hits remained {hits_before} -> {hits_after}. "
            "Confirm CACHE_TTL_SEC > 0 and single-worker/shared cache state."
        )
    print(
        f"[PASS] GET /routes/search (NDLS -> BGP, fog) -> {body1['count']} options "
        f"(first={ms1:.2f} ms, repeat={ms2:.2f} ms, cache hits {hits_before} -> {hits_after})"
    )
    checks_passed += 1

    # 5. GET /routes/simulate (trials=4000, fog, abs_diff <= 0.05)
    sim_params = {
        "train_no": "12310",
        "season": "fog",
        "layover_min": 60,
        "trials": 4000,
        "seed": 42,
    }
    status_sim, headers_sim, sim = _get_json(
        api_url, "/routes/simulate", params=sim_params, origin=origin_url
    )
    if status_sim != 200:
        raise RuntimeError(f"GET /routes/simulate returned HTTP {status_sim}, expected 200.")
    sim_ms = _assert_process_time(headers_sim, "GET /routes/simulate")
    if sim.get("trials") != 4000:
        raise RuntimeError(f"GET /routes/simulate returned trials={sim.get('trials')!r}, expected 4000.")
    abs_diff = sim.get("abs_diff")
    if not isinstance(abs_diff, (int, float)) or abs_diff > 0.05:
        raise RuntimeError(
            f"GET /routes/simulate abs_diff={abs_diff!r} exceeded tolerance 0.05."
        )
    print(
        f"[PASS] GET /routes/simulate (12310, fog, 60m, 4000 trials) -> "
        f"analytical={sim.get('analytical_miss_prob')}, sim={sim.get('simulated_miss_prob')}, "
        f"abs_diff={abs_diff} ({sim_ms:.2f} ms)"
    )
    checks_passed += 1

    print(f"\nLive verification passed ({checks_passed} checks OK).")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify a deployed Train Split-Quota & Delay-Aware Routing Engine API."
    )
    parser.add_argument(
        "--api",
        required=True,
        help="Deployed backend base URL (e.g., https://<your-service>.onrender.com)",
    )
    parser.add_argument(
        "--origin",
        required=False,
        default=None,
        help="Optional frontend origin URL to verify Access-Control-Allow-Origin CORS header.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        api_url = _normalize_url(args.api, "--api")
        origin_url = _normalize_url(args.origin, "--origin") if args.origin else None
        verify_live(api_url, origin_url=origin_url)
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
