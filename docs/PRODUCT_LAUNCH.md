# Product Launch Kit — v1.1.0

Release assets, social draft, Prometheus scrape snippet, and optional Docker Hub commands for **Train Split-Quota & Delay-Aware Routing Engine (`v1.1.0`)**.

> **Data Disclaimer:** All benchmarks and screenshots use the deterministically simulated Delhi–Patna–Howrah mainline & Bhagalpur/Sahibganj loop corridor (`24` stations, `34` trains, `data_source: "simulated_corridor_seed"`). No live IRCTC scraping or ticket data is used.

---

## GitHub Release Notes (`v1.1.0`)

**Highlights**
- **Side-by-Side Route Compare Drawer:** Pin up to 2 journeys from any search to compare strategy, total fare (`₹` diff badge), duration (`min` diff badge), delay miss risk `%`, leg availability, and score breakdown mini-bars (`Escape` to close).
- **Shareable Search Deep-Links:** Initial search state hydrates directly from URL query parameters (`src`, `dst`, `date`, `cls`, `season`, `sort`, constraint flags, and layover bounds), stays synced via `history.replaceState`, and includes a one-click **Copy Share Link** button with clipboard fallback.
- **Pure-Stdlib Prometheus `/metrics` Endpoint:** Zero new runtime dependencies. Exposes thread-safe aggregate request counters, cumulative duration, and live TTL cache gauges/counters using bounded low-cardinality labels only (`route_group`, `status_class`) — zero IPs, query parameters, or station codes leak into labels.
- **Tests & Versioning:** Added `backend/tests/test_day7_metrics.py` and `frontend/tests/searchUrl.test.mjs` (Node built-in `node:test`). Bumped FastAPI and frontend versions to `1.1.0`.

---

## Launch Post Draft (LinkedIn / X)

Built **Rail Split Router v1.1.0** — a full-stack delay-aware Indian rail routing engine exploring a classic problem: when direct tickets hit `WL`, is it better to stitch a **same-train split-quota (`GNWL`/`PQWL`) ticket** or take a **1-hop transfer**?

What it does:
- Compares `DIRECT`, `SPLIT_QUOTA_SAME_TRAIN` (0% missed-connection risk), and midnight-safe `TRANSFER_1HOP` routes
- Scores transfer risk analytically with a two-point log-normal model + deterministic Monte Carlo simulation (no `numpy`/`scipy` needed)
- New in v1.1.0:
  - Pin & compare any 2 routes side-by-side (exact `₹` diff, `min` diff, miss risk %, score bars)
  - Shareable URL deep-links with one-click copy
  - Pure-stdlib Prometheus `/metrics` endpoint with bounded labels only

Measured in-process benchmarks (`bench_routing.py`, Python 3.12.3, WSL Ubuntu, TTL cache `60s`, `TestClient` includes ~4.5 ms HTTP/JSON round-trip baseline):
- `NDLS → PNBE` (3A, fog): **18.16 ms cold → 4.83 ms warm (3.8x)**
- `NDLS → BGP` (3A, fog): **11.09 ms cold → 4.68 ms warm (2.4x)**
- `NDLS → HWH` (3A, fog): **10.30 ms cold → 4.84 ms warm (2.1x)**
- Monte Carlo `12310` (fog, 60m, 5,000 trials): **10.32 ms cold → 4.54 ms warm (2.3x)**

Note: Runs on a deterministically simulated 24-station / 34-train corridor seed (`DATA_ADAPTER=simulator`) — zero IRCTC scraping — with a documented `ExternalApiAdapterStub` ready for a licensed rail API.

Stack: FastAPI · React 18 · Vite · Tailwind CSS · Recharts · Docker · Nginx · GitHub Actions

---

## Prometheus Scrape Config Snippet

Add the following job to `prometheus.yml` to scrape the backend `/metrics` endpoint:

```yaml
scrape_configs:
  - job_name: "rail-split-router"
    metrics_path: /metrics
    scrape_interval: 15s
    static_configs:
      # Use "backend:8000" when running Prometheus on the Docker Compose rail-net network,
      # or "127.0.0.1:8000" for local WSL development.
      - targets: ["127.0.0.1:8000"]
```

Exported metrics:
- `rail_router_http_requests_total{route_group,status_class}` (counter)
- `rail_router_request_duration_ms_sum` (counter)
- `rail_router_request_duration_ms_count` (counter)
- `rail_router_cache_hits_total` (counter)
- `rail_router_cache_misses_total` (counter)
- `rail_router_cache_entries` (gauge)

---

## Optional Manual Docker Hub Publish Commands

> Not executed automatically. Run manually only when you want to publish container images.

```bash
# 1. Authenticate
docker login

# 2. Build & tag backend + frontend images
docker build -t ankushx24/rail-split-router-backend:1.1.0 -t ankushx24/rail-split-router-backend:latest ./backend
docker build --build-arg VITE_API_BASE_URL=/api -t ankushx24/rail-split-router-frontend:1.1.0 -t ankushx24/rail-split-router-frontend:latest ./frontend

# 3. Push tags
docker push ankushx24/rail-split-router-backend:1.1.0
docker push ankushx24/rail-split-router-backend:latest
docker push ankushx24/rail-split-router-frontend:1.1.0
docker push ankushx24/rail-split-router-frontend:latest
```
