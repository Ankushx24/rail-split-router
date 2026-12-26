# Changelog

All notable changes to the **Train Split-Quota & Delay-Aware Routing Engine** are documented in this file.

Entries prior to `1.0.0` summarize milestones from the project's actual `git log` history (commit hashes noted inline; no prior Git tags were created).

## [1.2.0] — 2026-12-26

### Added
- Pure-stdlib corridor seed integrity validator (`backend/scripts/validate_seed.py`) validating unique station codes, stop references, monotonic schedules/day offsets, positive telescopic fares, non-degenerate delay parameters (`median_min > 0`, `p90_min >= median_min`), valid pivot station codes, and reachability across all 4 demo corridors (`NDLS->BGP`, `NDLS->HWH`, `NDLS->PNBE`, `PNBE->HWH`). Wired into `.github/workflows/ci.yml`.
- Routing invariant and property test suite (`backend/tests/test_day8_invariants.py`) sweeping across all 4 demo corridors, 4 travel classes (`SL`, `3A`, `2A`, `CC`), and both seasons (`normal`, `fog`) for score bounds, zero split-quota miss probability, `confirmed_only`, `senior_friendly` thresholds, `avoid_night_switch` (`23:00–05:00`), and deterministic ordering/scores.
- Pure-stdlib concurrent load and thread-safety benchmark (`backend/scripts/bench_load.py`) running 96 mixed `/routes/search` and `/routes/simulate` requests (48 cold/unique + 48 warm/repeated) across 8 worker threads, verifying zero non-200 responses and exact `/metrics` counter/cache deltas.
- Optional Prometheus + Grafana monitoring overlay pack under `deploy/`: `deploy/monitoring/prometheus.yml`, Grafana datasource & dashboard provisioning, importable dashboard `deploy/monitoring/grafana/dashboards/rail-split-router.json` matching exact `backend/app/metrics.py` metric names, and `deploy/docker-compose.monitoring.yml` with env-configurable ports and Grafana password placeholder.

### Changed
- Bumped FastAPI `version="1.2.0"` in `backend/app/main.py`, bumped `frontend/package.json` and `frontend/package-lock.json` to `1.2.0` (via `npm version 1.2.0 --no-git-tag-version`), and updated the footer label in `frontend/src/App.jsx` to `v1.2.0`.
- Updated `README.md` with the measured concurrent load-benchmark table from `bench_load.py` and an **Optional Monitoring Stack (Prometheus + Grafana)** section.

## [1.1.0] — 2026-12-25

### Added
- Pure-stdlib thread-safe Prometheus metrics registry (`backend/app/metrics.py`) and `GET /metrics` endpoint returning `text/plain; version=0.0.4; charset=utf-8` with bounded low-cardinality labels (`route_group`, `status_class`), cumulative duration counters, and live TTL cache hits/misses/entries.
- Shareable search URL helper (`frontend/src/utils/searchUrl.js`) with `parseSearchFromQuery` / `buildSearchQuery`, URL hydration on load, `history.replaceState` sync after searches, and a compact **Copy Share Link** button with inline `"Link copied"` feedback and clipboard fallback.
- Side-by-side route compare drawer/bar (`frontend/src/components/CompareDrawer.jsx`) allowing up to 2 journeys to be pinned from `JourneyCard`, comparing fare diff (`₹`), duration diff (`min`), miss risk `%`, leg availability, and score breakdown mini-bars with `Escape` key dismissal.
- Automated tests: `backend/tests/test_day7_metrics.py` and `frontend/tests/searchUrl.test.mjs` (Node built-in `node:test`).
- Launch kit documentation (`docs/PRODUCT_LAUNCH.md`) with `v1.1.0` release notes, benchmark-grounded social post draft, Prometheus scrape config snippet, and optional Docker Hub publish commands.

### Changed
- Wired request recording into the FastAPI timing middleware and bumped FastAPI `version="1.1.0"` in `backend/app/main.py`.
- Bumped `frontend/package.json` and `frontend/package-lock.json` to `1.1.0` (via `npm version 1.1.0 --no-git-tag-version`).
- Updated footer label in `frontend/src/App.jsx` to `v1.1.0` and updated `README.md` with `/metrics`, Compare Drawer, Share Link, and `docs/PRODUCT_LAUNCH.md`.

## [1.0.0] — 2026-12-24

### Added
- Root release and contributor documentation: [`LICENSE`](LICENSE) (MIT), [`CHANGELOG.md`](CHANGELOG.md), and [`CONTRIBUTING.md`](CONTRIBUTING.md) with a step-by-step `DataSource` adapter guide.
- Pure-stdlib live deployment verification script (`backend/scripts/verify_live.py`) supporting `--api`, optional `--origin` CORS checks, 60-second cold-start timeouts, cache hit increment validation, and Monte Carlo accuracy assertions.
- Minimal rail/route SVG favicon (`frontend/public/favicon.svg`) and SEO / Open Graph metadata (`description`, `theme-color`, `og:title`, `og:description`, `og:type`) in `frontend/index.html`.

### Changed
- Polished FastAPI OpenAPI metadata (`title`, `version="1.0.0"`, `description`, `openapi_tags`, and concise endpoint `summary` labels) in `backend/app/main.py` while keeping all JSON response payloads strictly backwards-compatible.
- Bumped `frontend/package.json` and `frontend/package-lock.json` to `1.0.0` (via `npm version 1.0.0 --no-git-tag-version`).
- Finalized `README.md` with release/doc links and live verification CLI usage while keeping measured benchmark figures unchanged.

## [0.5.0] — 2026-12-23 (`a05a806`, Day 5)

### Added
- Cloud deployment configs: `render.yaml` (Render Blueprint for FastAPI backend with `CORS_ORIGINS` dashboard env var) and `frontend/vercel.json` (SPA rewrite and security headers).
- Strict `CORS_ORIGINS` environment variable parser rejecting wildcard `*` origins, with unit tests in `backend/tests/test_day5_deployment.py`.
- In-process end-to-end API smoke check (`backend/scripts/smoke_check.py`) covering health, corridor overview, all 4 demo corridors × both seasons, Monte Carlo accuracy, cache hits, and 404 handling.
- Cold-start UX in the React client (`frontend/src/api/client.js`, `App.jsx`, `DelaySimulationModal.jsx`) with a 3-second startup notice and 45-second timeout.
- Interview prep guide (`docs/INTERVIEW_PREP.md`) and screenshot capture notes (`docs/screenshots/README.md`).

## [0.4.0] — 2026-12-22 (`d76c0b0`, Day 4)

### Added
- Thread-safe bounded FIFO in-memory TTL cache (`backend/app/cache.py`) wired into `/routes/search` and `/routes/simulate` with live stats exposed in `GET /health`.
- `X-Process-Time-Ms` response timing middleware and pluggable `DataSource` adapter factory (`DATA_ADAPTER=simulator` | `external_stub`).
- `ExternalApiAdapterStub` (`backend/app/adapters/external_api_stub.py`) documenting the live rail API contract and returning structured HTTP `501` responses.
- Cold vs warm latency benchmark script (`backend/scripts/bench_routing.py`) and hardening tests (`backend/tests/test_day4_api_hardening.py`).
- Multi-stage Dockerfiles, Nginx `/api/` reverse proxy, `docker-compose.yml`, GitHub Actions CI (`.github/workflows/ci.yml`), and `docs/ARCHITECTURE.md`.

## [0.3.0] — 2026-12-21 (`d8a716d`, Day 3)

### Added
- Deterministic pure-stdlib Monte Carlo transfer delay simulator (`backend/app/engine/monte_carlo.py`) and `GET /routes/simulate` endpoint with percentiles, 15-minute histogram bins, and layover sensitivity curve.
- `GET /corridor/overview` endpoint and Day 3 tests (`backend/tests/test_day3_monte_carlo.py`).
- Interactive React 18 + Vite + Tailwind CSS + Recharts dashboard (`frontend/`) with searchable station pickers, 4 demo corridor presets, filter controls, journey cards, and the Monte Carlo simulation modal.

## [0.2.0] — 2026-12-20 (`54209c8`, Day 2)

### Added
- Time-expanded 1-hop routing engine (`backend/app/engine/router.py`) supporting `DIRECT`, `SPLIT_QUOTA_SAME_TRAIN` stitching, and midnight-rollover-safe `TRANSFER_1HOP` searches.
- Analytical two-point log-normal delay-risk scorer (`backend/app/engine/delay_risk.py`) and telescopic fare calculator (`backend/app/utils.py`).
- Constraint filters (`avoid_night_switch`, `senior_friendly`, `confirmed_only`), sort modes, transparent 0–100 score breakdowns, `GET /routes/search`, and Day 2 routing tests (`backend/tests/test_day2_routing.py`).

## [0.1.0] — 2026-12-19 (`73ad64a`, Day 1)

### Added
- FastAPI application scaffold (`backend/app/main.py`) and Pydantic schema models (`backend/app/models.py`).
- Abstract `DataSource` interface (`backend/app/adapters/base.py`) and deterministic `SimulatorAdapter` (`backend/app/adapters/simulator.py`).
- Seed generator (`backend/scripts/seed_corridor.py`), simulated Delhi–Patna–Howrah & Bhagalpur loop dataset (`backend/data/corridor_seed.json`), and Day 1 seed tests (`backend/tests/test_day1_seed.py`).
