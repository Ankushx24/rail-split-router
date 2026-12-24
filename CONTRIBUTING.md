# Contributing

Thanks for contributing to the **Train Split-Quota & Delay-Aware Routing Engine**. Please keep all changes honest about simulated data, backwards-compatible with existing API schemas, and free of unnecessary runtime dependencies.

## 1. Local Development Setup (WSL Ubuntu)

Keep the repository inside native WSL Ubuntu at `~/Projects/rail-split-router` (avoid `/mnt/d/...` for performance and file-watching stability) and use **Linux LF line endings**.

### Backend (`http://127.0.0.1:8000`)

```bash
cd ~/Projects/rail-split-router/backend
python3 -m venv .venv            # first time only
source .venv/bin/activate
pip install -r requirements.txt  # first time only
cp .env.example .env             # optional
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive OpenAPI documentation is served at `http://127.0.0.1:8000/docs`.

### Frontend (`http://127.0.0.1:5173`)

```bash
cd ~/Projects/rail-split-router/frontend
npm ci          # first time only
npm run dev
```

When changing `frontend/package.json`, keep `frontend/package-lock.json` in sync so GitHub Actions `npm ci` passes.

## 2. Verification Checks

Before opening a pull request, run the test suite, smoke check, benchmarks (when touching routing/caching), and frontend production build inside WSL:

```bash
# Backend unit & integration tests
cd ~/Projects/rail-split-router/backend
.venv/bin/pytest -v

# End-to-end API smoke check (TestClient, no lingering server)
.venv/bin/python scripts/smoke_check.py

# Cold vs warm latency benchmarks
.venv/bin/python scripts/bench_routing.py

# Live deployment verifier syntax check (or pass --api <url> against a running instance)
python3 -m py_compile scripts/verify_live.py

# Frontend production build
cd ~/Projects/rail-split-router/frontend
npm run build
```

## 3. Implementing a Real `DataSource` Adapter

The routing engine (`backend/app/engine/router.py`), delay-risk scorer (`delay_risk.py`), and Monte Carlo simulator (`monte_carlo.py`) depend **only** on the abstract `DataSource` interface in `backend/app/adapters/base.py`. You can replace `ExternalApiAdapterStub` with a licensed live rail data provider **without modifying any engine code**.

> **Compliance rule:** Only integrate licensed/authorized rail APIs. Do **not** scrape IRCTC and do **not** commit real API keys or tokens.

### Step-by-step guide

1. **Create your adapter module** under `backend/app/adapters/` (for example, `licensed_provider.py`) subclassing `DataSource`:
   - Reference `backend/app/adapters/external_api_stub.py` for the expected constructor config and mapping notes.
   - Read credentials and timeouts from environment variables:
     - `EXTERNAL_API_BASE_URL` — provider HTTPS base URL.
     - `EXTERNAL_API_KEY` — API key/token sent via HTTP headers (never commit secrets).
     - `EXTERNAL_API_TIMEOUT_SEC` — optional per-request timeout (default `10.0`).

2. **Implement all 3 metadata properties:**
   - `name` — short unique adapter identifier (e.g., `"licensed_provider"`).
   - `data_source` — dataset provenance string returned in API payloads.
   - `disclaimer` — clear human-readable description of data source, caching window, and limits.

3. **Implement all 6 `DataSource` methods**, returning the exact Pydantic models from `backend/app/models.py`:
   - `get_stations() -> list[Station]` — map station `code`, `name`, `state`, `zone`, `branch`, `is_junction`, `km_marker`.
   - `get_trains() -> list[Train]` — map train metadata, `days_of_run`, `classes`, ordered `stops` with `day_offset`, and `delay_profile`.
   - `get_train(train_no: str) -> Train | None` — fetch a single timetable and return `None` on upstream `404`.
   - `find_direct_trains(source, dest, travel_date, travel_class="3A") -> list[DirectTrainResult]` — normalize durations, classes, and fares.
   - `get_availability(train_no, from_code, to_code, travel_class, travel_date) -> AvailabilitySnapshot` — normalize `CNF`/`RAC`/`WL` status + quota and set `simulated=False`.
   - `get_delay_profile(train_no, season="normal") -> DelayMetrics` — map historical delay stats to `median_min` and `p90_min`.

4. **Add operational safeguards inside the adapter:**
   - Enforce client-side timeouts (`EXTERNAL_API_TIMEOUT_SEC`), rate limiting, and exponential backoff on HTTP `429` / `5xx`.
   - Cache static timetables longer (hours/days) and availability snapshots briefly (30–120s) to stay within provider quotas.
   - Note that `app/main.py`'s `TTLCache` already keys cached `/routes/search` and `/routes/simulate` responses by `adapter.name`.

5. **Register the adapter in `backend/app/main.py`:**
   - Import and export it in `backend/app/adapters/__init__.py`.
   - Add an `if resolved == "<your_adapter_name>":` branch inside `create_adapter()` in `backend/app/main.py`, and list it in the `ValueError` message for unsupported values.
   - Activate it at runtime with `DATA_ADAPTER=<your_adapter_name>`.

6. **Verify with mocked tests:**
   - Add unit tests under `backend/tests/` mocking upstream HTTP responses (do not call live paid APIs in CI).
   - Confirm `pytest -v` and `scripts/smoke_check.py` still pass with `DATA_ADAPTER=simulator` as the default.

## 4. Pull Request Checklist

- Do not break Days 1–5 endpoint paths, query parameters, or JSON response shapes.
- Do not add new runtime dependencies unless strictly justified.
- Do not commit `.venv/`, `node_modules/`, `dist/`, `__pycache__/`, or `.env`.
- Keep documentation honest about simulated vs. live data and measured vs. estimated numbers.
