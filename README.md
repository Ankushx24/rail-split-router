# Train Split-Quota & Delay-Aware Routing Engine

A corridor routing engine and interactive dashboard designed to explore **split-quota ticketing** (e.g., stitching `GNWL`/`PQWL` segments), **Monte Carlo delay simulation**, and **delay-aware transfers** across busy Indian rail corridors.

> **Current Status — Day 3 (Monte Carlo Delay Simulation Engine + React/Vite Interactive Dashboard)**
> Builds on Day 1 (FastAPI foundation + `DataSource` adapter + deterministic corridor seed) and Day 2 (analytical log-normal delay-risk scoring, same-train split-quota stitching, 1-hop time-expanded routing, constraint filters, and `GET /routes/search`) with:
> - Pure-stdlib deterministic **Monte Carlo log-normal delay simulator** (`backend/app/engine/monte_carlo.py`)
> - New endpoints: **`GET /routes/simulate`** and **`GET /corridor/overview`**
> - Interactive **React + Vite + Tailwind CSS + Recharts** dashboard (`frontend/`) with searchable stations, demo corridor chips, constraint toggles, transparent score breakdowns, and a live Monte Carlo Simulation modal.
>
> Docker/Compose deployment, Redis/Postgres, live RapidAPI integration, authentication, and cloud deploy configs remain intentionally deferred to Days 4–5.

## Day 3 — Monte Carlo Delay Simulation (`backend/app/engine/monte_carlo.py`)

Uses only Python stdlib (`random.Random`, `math.log`, `math.exp`, `math.floor`) to sample delays from the same two-point log-normal parameterization (`median_min`, `p90_min`, `Z_90 = 1.2815515655`) used by Day 2's analytical scorer (`delay_risk.py`):

- `simulated_miss_prob`: fraction of samples strictly greater than `layover_min` (rounded to 4 decimals)
- `analytical_miss_prob`: cross-checked directly against `assess_delay_risk(...)`
- `abs_diff`: `|simulated_miss_prob - analytical_miss_prob|`
- Distribution percentiles: `p50_min`, `p75_min`, `p90_min`, `p95_min`, `max_sample_min`
- Histogram: 15-minute buckets over `[0, 180)` plus `180+` overflow bin with `{ label, start_min, end_min, count, pct, cumulative_pct }`
- Layover sensitivity curve: sweeps `[15, 30, 45, 60, 90, 120, 150, 180, 240]` minutes returning `{ layover_min, analytical_miss_prob, simulated_miss_prob }`
- Cleanly handles degenerate inputs (`median_min <= 0`, `p90_min <= median_min`, zero-variance distributions) without domain errors.

## API Endpoints

| Endpoint | Description |
| --- | --- |
| `GET /health` | Health check, active adapter, station/train counts, and simulated-data disclaimer |
| `GET /corridor/overview` | Corridor metadata, branch/train-type counts, overnight run count, route variants, and 4 curated demo corridors (`NDLS → BGP`, `NDLS → HWH`, `NDLS → PNBE`, `PNBE → HWH`) |
| `GET /stations` | Station list with optional `?q=` code/name filter |
| `GET /trains` | Train summary list with optional `?train_type=` filter |
| `GET /trains/{train_no}` | Full train timetable stops and seasonal delay profile |
| `GET /routes/direct` | Direct trains for `(source, dest, date, travel_class)` |
| `GET /routes/search` | Ranked `DIRECT`, `SPLIT_QUOTA_SAME_TRAIN`, and `TRANSFER_1HOP` journeys with `season`, `avoid_night_switch`, `senior_friendly`, `confirmed_only`, `min_layover_min`, `max_layover_min`, and `sort_by` |
| `GET /routes/simulate` | Monte Carlo simulation for `(train_no, season, layover_min [1..720], trials [500..10000], seed)` returning KPIs, histogram bins, and layover sensitivity curve |

CORS allows both `http://localhost:5173` and `http://127.0.0.1:5173`.

## Day 2 Routing Strategies & Scoring

`GET /routes/search` evaluates three journey strategies over the active `DataSource` adapter:

1. **`DIRECT`**: Direct trains running `source -> dest` on `date` in `travel_class`.
2. **`SPLIT_QUOTA_SAME_TRAIN`**: For direct trains not already `CNF`, evaluates intermediate pivot stops along the *same physical train run* (leg 2 date shifted by `pivot.day_offset - source.day_offset`). Retains up to the top 2 split pivots per train that strictly improve availability over direct. Sets `same_train = true`, `delay_risk.risk_tier = "SAME_TRAIN"` (`miss_probability = 0.0`), and exposes `direct_fare_diff_inr`.
3. **`TRANSFER_1HOP`**: Lightweight time-expanded graph search connecting `(train1: source -> hub)` to `(train2: hub -> dest)` with `train1 != train2` and `min_layover_min <= layover_min <= max_layover_min`. Handles midnight rollover cleanly and deduplicates `(train1, hub, train2)` keeping the shortest valid layover.

Score breakdown (`0–100`): `availability_score` (0–35) + `duration_score` (0–25) + `fare_score` (0–20) + `reliability_score` (0–20) + `transfer_penalty` (`0` direct, `-2` same-train split, `-8` 1-hop, `-11` night-switch 1-hop), clamped to `[0, 100]`.

## Simulated Data & Adapter Pattern

- **Honest data label:** All schedules, availability snapshots (`CNF` / `RAC` / `WL` + `GNWL` / `PQWL`), and seasonal delay profiles (`normal` / `fog`) are **simulated** from a deterministic corridor seed (`data_source: "simulated_corridor_seed"`).
- **Pluggable `DataSource` adapter:** `backend/app/adapters/base.py` defines the provider contract; `SimulatorAdapter` (`backend/app/adapters/simulator.py`) hashes `(SEED_RANDOM_STATE, train_no, from_code, to_code, travel_class, travel_date)` via SHA-256 for deterministic outputs.

## Corridor Summary

- **Stations (24):** Delhi–Patna–Howrah mainline (`NDLS`, `ANVT`, `GZB`, `ALJN`, `TDL`, `ETW`, `CNB`, `PRYJ`, `DDU`, `BXR`, `ARA`, `PNBE`, `MKA`, `KIUL`, `JAJ`, `JSME`, `ASN`, `DGR`, `BWN`, `HWH`) plus the Sahibganj loop branch east of `KIUL` (`JMP`, `BGP`, `SBG`, `MLDT`).
- **Trains (34):** Mix of `Rajdhani`, `Vande Bharat`, `Superfast`, and `Mail/Express` services in both directions, including overnight trains crossing midnight (`day_offset` rollover).

## Project Structure

```text
rail-split-router/
├── .gitignore
├── README.md
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── data/
│   │   └── corridor_seed.json
│   ├── scripts/
│   │   └── seed_corridor.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── models.py
│   │   ├── utils.py
│   │   ├── adapters/
│   │   │   ├── __init__.py
│   │   │   ├── base.py
│   │   │   └── simulator.py
│   │   └── engine/
│   │       ├── __init__.py
│   │       ├── delay_risk.py
│   │       ├── monte_carlo.py
│   │       └── router.py
│   └── tests/
│       ├── test_day1_seed.py
│       ├── test_day2_routing.py
│       └── test_day3_monte_carlo.py
└── frontend/
    ├── .env.example
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── main.jsx
        ├── index.css
        ├── App.jsx
        ├── api/
        │   └── client.js
        └── components/
            ├── StationSelect.jsx
            ├── JourneyCard.jsx
            └── DelaySimulationModal.jsx
```

## WSL Ubuntu Setup & Run Commands (2 Terminals)

Run all commands inside **native WSL Ubuntu** at `~/Projects/rail-split-router`:

### Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`)

```bash
cd ~/Projects/rail-split-router/backend
source .venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

First-time backend setup:
```bash
cd ~/Projects/rail-split-router/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python scripts/seed_corridor.py
pytest -v
```

### Terminal 2 — React/Vite Frontend (`http://127.0.0.1:5173`)

```bash
cd ~/Projects/rail-split-router/frontend
npm install   # first time only
npm run dev
```

Optional: copy `frontend/.env.example` to `frontend/.env` to customize `VITE_API_BASE_URL` (defaults to `http://127.0.0.1:8000`).

### Example API Smoke Tests

```bash
curl http://127.0.0.1:8000/corridor/overview
curl "http://127.0.0.1:8000/routes/search?source=NDLS&dest=BGP&date=2026-12-25&travel_class=3A&season=fog"
curl "http://127.0.0.1:8000/routes/simulate?train_no=12310&season=fog&layover_min=60&trials=2000"
```
