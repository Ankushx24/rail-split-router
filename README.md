# Train Split-Quota & Delay-Aware Routing Engine

A full-stack corridor routing engine and interactive dashboard for exploring **same-train split-quota ticketing** (`GNWL`/`PQWL` stitching), **1-hop time-expanded transfers**, **analytical log-normal delay-risk scoring**, and **deterministic Monte Carlo delay simulation** across the Delhi–Patna–Howrah mainline and Bhagalpur/Sahibganj loop corridor.

> **Data Disclaimer:** All timetables (`24` stations, `34` trains), availability snapshots (`CNF` / `RAC` / `WL`), and seasonal delay profiles (`normal` vs `fog`) are **deterministically simulated** from `backend/data/corridor_seed.json` (`data_source: "simulated_corridor_seed"`). No IRCTC scraping or live ticket data is used. A ready-to-implement `ExternalApiAdapterStub` documents the exact contract for swapping in a licensed live rail API later.

## Feature Highlights

- **3 Routing Strategies:** `DIRECT`, `SPLIT_QUOTA_SAME_TRAIN` (up to 2 strictly improving pivot splits per train with telescopic fare delta), and `TRANSFER_1HOP` (midnight-rollover-safe time-expanded search).
- **Analytical + Monte Carlo Delay Risk:** Pure-stdlib two-point log-normal survival model (`delay_risk.py`) paired with deterministic Monte Carlo simulation (`monte_carlo.py`), percentiles (`p50`/`p75`/`p90`/`p95`/`max`), 15-minute delay histogram, and layover sensitivity curve.
- **Constraint Filters & Transparent Scoring:** `avoid_night_switch` (`[23:00, 05:00)`), `senior_friendly`, `confirmed_only`, `sort_by` (`recommended`, `fastest`, `cheapest`, `safest`), and full `0–100` score breakdowns.
- **Interactive Dashboard:** React 18 + Vite + Tailwind CSS + Recharts frontend with searchable station pickers, 4 demo corridor presets, filter controls, a **Side-by-Side Route Compare Drawer** (pin any 2 routes), **Shareable Search Deep-Links** (**Copy Share Link**), and a live Monte Carlo simulation modal.
- **Hardened Backend & Observability (v1.2.0):**
  - Thread-safe bounded FIFO in-memory TTL cache (`backend/app/cache.py`, configurable via `CACHE_TTL_SEC` / `CACHE_MAX_SIZE`, disable-able with `CACHE_TTL_SEC=0`).
  - `X-Process-Time-Ms` response timing middleware, live `cache` stats in `GET /health`, and a pure-stdlib Prometheus `GET /metrics` endpoint (`backend/app/metrics.py`) with bounded low-cardinality labels (`route_group`, `status_class`).
  - Pluggable `DataSource` layer supporting `DATA_ADAPTER=simulator` (default) and `DATA_ADAPTER=external_stub` (returns structured HTTP `501`).
  - Seed integrity validator (`scripts/validate_seed.py`), routing invariant tests (`test_day8_invariants.py`), concurrent load benchmark (`scripts/bench_load.py`), and an optional Prometheus + Grafana Docker Compose overlay (`deploy/docker-compose.monitoring.yml`).
  - Polished FastAPI OpenAPI docs (`/docs`, `version="1.2.0"`), multi-stage Dockerfiles, Nginx `/api/` reverse proxy, `docker-compose.yml`, and GitHub Actions CI.

## Measured Benchmarks

Measured inside WSL Ubuntu via `backend/.venv/bin/python scripts/bench_routing.py` (`Python 3.12.3 | Linux x86_64 | cold_runs=20, warm_runs=50, cache_ttl_sec=60.0, cache_max_size=256`, FastAPI `TestClient` in-process HTTP round-trip, `date=2026-12-25`):

| Workload | Cold Median (ms) | Cold p95 (ms) | Warm Median (ms) | Warm p95 (ms) | Speedup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Search `NDLS → BGP` (3A, fog) | 11.09 | 12.39 | 4.68 | 5.10 | 2.4x |
| Search `NDLS → HWH` (3A, fog) | 10.30 | 10.86 | 4.84 | 5.20 | 2.1x |
| Search `NDLS → PNBE` (3A, fog) | 18.16 | 21.47 | 4.83 | 5.31 | 3.8x |
| Search `PNBE → HWH` (3A, normal) | 9.60 | 10.37 | 4.79 | 6.94 | 2.0x |
| Simulate `12310` (fog, 60m, 2000 trials) | 7.16 | 7.90 | 4.68 | 5.47 | 1.5x |
| Simulate `12310` (fog, 60m, 5000 trials) | 10.32 | 10.97 | 4.54 | 5.03 | 2.3x |

*Note:* Warm numbers include FastAPI `TestClient` HTTP/JSON round-trip overhead (~4.5 ms baseline in-process); cache hits bypass routing graph expansion and Monte Carlo sampling completely.

### Concurrent Load & Thread-Safety Benchmark

Measured inside WSL Ubuntu via `backend/.venv/bin/python scripts/bench_load.py` (`Python 3.12.3 | Linux x86_64 | workers=8 | total_requests=96 (cold=48, warm=48) | cache_ttl_sec=60.0, cache_max_size=256`, per-thread FastAPI `TestClient` issuing mixed `/routes/search` and `/routes/simulate` requests):

| Phase / Slice | Requests | Throughput (req/s) | p50 (ms) | p95 (ms) | Cache Hit Rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cold / Unique | 48 | 53.5 | 148.67 | 196.69 | 0.0% |
| Warm / Repeated | 48 | 80.0 | 98.70 | 114.28 | 100.0% |
| Combined Total | 96 | 64.2 | 109.37 | 187.71 | 50.0% |
| `/routes/search` (all) | 48 | - | 115.24 | 196.69 | - |
| `/routes/simulate` (all) | 48 | - | 106.28 | 167.08 | - |

*Verified:* `non_200=0`, `/metrics` request deltas matched (`search=48/48`, `simulate=48/48`), and cache deltas matched (`hits=48`, `misses=48`). Per-request latencies reflect in-process `TestClient` + Python GIL serialization across 8 concurrent threads rather than raw network latency.

## API Endpoints

| Endpoint | Description |
| --- | --- |
| `GET /health` | Health status, active adapter, station/train counts, disclaimer, and live `cache` stats |
| `GET /metrics` | Pure-stdlib Prometheus metrics exposition (`text/plain; version=0.0.4`) with bounded labels |
| `GET /corridor/overview` | Corridor metadata, branch/train-type counts, overnight count, and 4 demo corridors |
| `GET /stations` | Station list with optional `?q=` code/name search |
| `GET /trains` | Train summaries with optional `?train_type=` filter |
| `GET /trains/{train_no}` | Full timetable stops and seasonal delay profile |
| `GET /routes/direct` | Direct trains for `(source, dest, date, travel_class)` |
| `GET /routes/search` | Ranked `DIRECT`, `SPLIT_QUOTA_SAME_TRAIN`, and `TRANSFER_1HOP` journeys (cached) |
| `GET /routes/simulate` | Deterministic Monte Carlo simulation & sensitivity curve (cached) |

## Documentation & Release Links

- [Architecture (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md) — Mermaid system diagram, mathematical derivations, telescopic fare slabs, and scoring weights.
- [Interview Prep (`docs/INTERVIEW_PREP.md`)](docs/INTERVIEW_PREP.md) — Placement/demo talking points and design trade-offs.
- [Product Launch Kit (`docs/PRODUCT_LAUNCH.md`)](docs/PRODUCT_LAUNCH.md) — `v1.1.0` release notes, benchmark-grounded post draft, Prometheus scrape config, and optional Docker Hub snippet.
- [Contributing (`CONTRIBUTING.md`)](CONTRIBUTING.md) — Local WSL setup, verification commands, and step-by-step `DataSource` adapter guide.
- [Changelog (`CHANGELOG.md`)](CHANGELOG.md) — Release history mapped from actual Git commits through `1.2.0`.
- [License (`LICENSE`)](LICENSE) — MIT License (`Copyright (c) 2026 Ankush Gupta`).
- [Screenshots Guide (`docs/screenshots/README.md`)](docs/screenshots/README.md) — Manual capture notes for adding dashboard screenshots.

## Cloud Deployment (Render + Vercel)

This repo ships ready-to-use deployment configs for free-tier split hosting without changing application code:

- **Backend (Render):** Use root [`render.yaml`](render.yaml) Blueprint (`rootDir: backend`, `buildCommand: pip install -r requirements.txt`, `startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT`, `healthCheckPath: /health`).
  - Default env vars: `DATA_ADAPTER=simulator`, `CACHE_TTL_SEC=60`.
  - Set **`CORS_ORIGINS`** (`sync: false`) in the Render dashboard to your exact comma-separated frontend origin(s), e.g. `https://your-app.vercel.app` (no wildcard `*`; defaults to `http://localhost:5173,http://127.0.0.1:5173` locally).
- **Frontend (Vercel):** Import the repo with **Root Directory** set to `frontend/`. [`frontend/vercel.json`](frontend/vercel.json) provides the SPA rewrite to `/index.html` and security headers matching `frontend/nginx.conf` (`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`).
  - Set **`VITE_API_BASE_URL`** in Vercel project settings to your deployed Render URL (e.g. `https://rail-split-router-api.onrender.com`).
- **Cold-start UX:** Requests taking longer than `3s` display a subtle `"API is starting up (free-tier cold start can take a few seconds)..."` notice in the UI, with a `45s` timeout so waking containers do not immediately fail.
- **Live deployment verification:** After deploying, run the zero-dependency stdlib verifier (`60s` request timeout for cold starts):

```bash
python3 backend/scripts/verify_live.py --api https://<your-api-url> --origin https://<your-frontend-url>
```

## Quick Start — Docker Compose

```bash
cd ~/Projects/rail-split-router
docker compose up --build
```

- Web UI: `http://localhost:8080` (Nginx serves SPA and proxies `/api/*` to `backend:8000/*`)
- Default env overrides: `DATA_ADAPTER=simulator`, `CACHE_TTL_SEC=60`, `CACHE_MAX_SIZE=256`

To stop and clean up:

```bash
docker compose down
```

## Optional Monitoring Stack (Prometheus + Grafana)

Layer the optional monitoring overlay on top of the main Compose file to scrape `backend:8000/metrics` (`scrape_interval: 15s`) and auto-provision a Grafana dashboard covering request rate by `route_group`, average latency (ms), cache hit rate, live cache entries, and `4xx`/`5xx` error ratios:

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.monitoring.yml up --build
```

- Prometheus UI: `http://localhost:9090` (override host port via `PROMETHEUS_PORT`)
- Grafana UI: `http://localhost:3000` (override host port via `GRAFANA_PORT`)
- Grafana credentials: set `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` (defaults to `admin` / `local-dev-change-me` — **local-dev placeholder only**, change in any shared environment).
- Validate merged YAML syntax without starting containers:

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.monitoring.yml config >/dev/null
```

## Local Development (WSL Ubuntu)

Run inside native WSL Ubuntu at `~/Projects/rail-split-router`:

### Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`)

```bash
cd ~/Projects/rail-split-router/backend
python3 -m venv .venv            # first time only
source .venv/bin/activate
pip install -r requirements.txt  # first time only
cp .env.example .env             # optional
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Run tests, smoke check & benchmarks:

```bash
cd ~/Projects/rail-split-router/backend
.venv/bin/pytest -v
.venv/bin/python scripts/validate_seed.py
.venv/bin/python scripts/smoke_check.py
.venv/bin/python scripts/bench_routing.py
.venv/bin/python scripts/bench_load.py
```

### Terminal 2 — React/Vite Frontend (`http://127.0.0.1:5173`)

```bash
cd ~/Projects/rail-split-router/frontend
npm ci          # first time only
npm run dev
```

Frontend defaults to `VITE_API_BASE_URL=http://127.0.0.1:8000` in development and `/api` inside Docker builds.

## Project Structure

```text
rail-split-router/
├── .github/workflows/ci.yml
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE
├── docker-compose.yml
├── deploy/
│   ├── docker-compose.monitoring.yml
│   └── monitoring/
│       ├── prometheus.yml
│       └── grafana/
│           ├── dashboards/rail-split-router.json
│           └── provisioning/{datasources/prometheus.yml,dashboards/dashboards.yml}
├── docs/
│   ├── ARCHITECTURE.md
│   ├── INTERVIEW_PREP.md
│   ├── PRODUCT_LAUNCH.md
│   └── screenshots/README.md
├── render.yaml
├── backend/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── .env.example
│   ├── requirements.txt
│   ├── data/corridor_seed.json
│   ├── scripts/
│   │   ├── seed_corridor.py
│   │   ├── validate_seed.py
│   │   ├── smoke_check.py
│   │   ├── bench_routing.py
│   │   ├── bench_load.py
│   │   └── verify_live.py
│   ├── app/
│   │   ├── cache.py
│   │   ├── main.py
│   │   ├── metrics.py
│   │   ├── models.py
│   │   ├── utils.py
│   │   ├── adapters/{base.py,simulator.py,external_api_stub.py}
│   │   └── engine/{delay_risk.py,monte_carlo.py,router.py}
│   └── tests/
│       ├── test_day1_seed.py
│       ├── test_day2_routing.py
│       ├── test_day3_monte_carlo.py
│       ├── test_day4_api_hardening.py
│       ├── test_day5_deployment.py
│       ├── test_day7_metrics.py
│       └── test_day8_invariants.py
└── frontend/
    ├── Dockerfile
    ├── .dockerignore
    ├── index.html
    ├── nginx.conf
    ├── vercel.json
    ├── package.json
    ├── package-lock.json
    ├── vite.config.js
    ├── public/favicon.svg
    ├── tests/
    │   └── searchUrl.test.mjs
    └── src/
        ├── api/client.js
        ├── utils/searchUrl.js
        ├── App.jsx
        └── components/{StationSelect.jsx,JourneyCard.jsx,CompareDrawer.jsx,DelaySimulationModal.jsx}
```

## Suggested GitHub About & Topics

- **About:** Delay-aware Indian rail routing engine comparing direct trains, same-train split-quota stitching (GNWL/PQWL), and 1-hop transfers using log-normal risk scoring, Monte Carlo simulation, FastAPI TTL caching, and React/Vite + Recharts.
- **Topics:** `fastapi`, `react`, `vite`, `tailwindcss`, `recharts`, `monte-carlo-simulation`, `routing-engine`, `python`, `docker`, `nginx`, `indian-railways`, `time-expanded-graph`
