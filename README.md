# Train Split-Quota & Delay-Aware Routing Engine

A corridor routing backend designed to explore **split-quota ticketing** (e.g., stitching `GNWL`/`PQWL` segments) and **delay-aware transfers** across busy Indian rail corridors.

> **Current Status — Day 2 (Routing Graph, Split-Quota Stitching & Delay-Risk Scoring Engine)**
> Includes the Day 1 FastAPI foundation + `DataSource` adapter + deterministic corridor seed, plus Day 2 pure-stdlib analytical log-normal delay-risk scoring, same-train split-quota stitching, 1-hop time-expanded routing, constraint filters (`avoid_night_switch`, `senior_friendly`, `confirmed_only`), transparent `0–100` scoring, and `GET /routes/search`.
> Monte Carlo chart endpoints, Redis/Postgres, live RapidAPI integration, auth, Docker deployment, and the React UI are intentionally deferred to Days 3–5.

## Day 2 Routing Strategies

`GET /routes/search` evaluates three journey strategies over the active `DataSource` adapter:

1. **`DIRECT`**: Direct trains running `source -> dest` on `date` in `travel_class`.
2. **`SPLIT_QUOTA_SAME_TRAIN`**: For direct trains that are not already `CNF`, evaluates intermediate pivot stops along the *same physical train run* (leg 1 on `date`, leg 2 shifted by `pivot.day_offset - source.day_offset`). Keeps up to the top 2 split pivots per train where combined availability strictly improves over direct (preferring `CNF + CNF`, then higher combined confirmation probability, lowest combined fare, and longer pivot halt). Sets `same_train = true`, `delay_risk.risk_tier = "SAME_TRAIN"` (`miss_probability = 0.0`), and exposes `direct_fare_diff_inr` so any telescopic fare premium is transparent.
3. **`TRANSFER_1HOP`**: Lightweight time-expanded graph search connecting `(train1: source -> hub)` to `(train2: hub -> dest)` with `train1 != train2` and `min_layover_min <= layover_min <= max_layover_min`. Indexes departures across `date` and `date + 1 day` (expanding automatically if an overnight leg-1 arrival plus `max_layover_min` spills across midnight). Follows Day 1's boarding-date `days_of_run` convention (`d.strftime("%a") in train.days_of_run`). Deduplicates `(train1, hub, train2)` keeping the shortest valid layover.

Both `/routes/direct` and `/routes/search` reuse the shared telescopic fare helper in `backend/app/utils.py`.

### Analytical Log-Normal Delay-Risk Scoring (`backend/app/engine/delay_risk.py`)

Uses only Python stdlib (`math.log`, `math.erf`, `math.sqrt`) to fit a two-point log-normal distribution from the inbound train's seasonal `delay_profile[season]` (`median_min`, `p90_min`):

- $\mu = \ln(m)$
- $\sigma = (\ln(p_{90}) - \ln(m)) / 1.2815515655$
- $P(\text{delay} > \text{layover}) = 1 - \Phi\left(\frac{\ln(\text{layover}) - \mu}{\sigma}\right)$, clamped to `[0.0, 1.0]` and rounded to 4 decimals
- `effective_buffer_min = layover_min - p90_min`
- Risk tiers: `LOW` (`< 0.10`), `MEDIUM` (`0.10 <= p < 0.30`), `HIGH` (`>= 0.30`), `SAME_TRAIN` (`0.0` for direct / same-train split-quota)
- Degenerate inputs (`layover_min <= 0`, `median_min <= 0`, `p90_min <= median_min`) are handled safely without domain errors.

### Filters & Transparent Scoring (`0–100`)

- `avoid_night_switch`: Drops `TRANSFER_1HOP` journeys where hub arrival or leg-2 departure falls in `[23:00, 05:00)` (`1380..1439` or `0..299`). Same-train split-quota options are retained with a warning.
- `senior_friendly`: Drops `TRANSFER_1HOP` journeys with `layover_min < 60`, short intermediate hub halt `< 5 min` (origin/terminus stops with `halt_min == 0` are not treated as brief intermediate halts), or `delay_risk.risk_tier == "HIGH"`.
- `confirmed_only`: Keeps only journeys where every leg has `status == "CNF"`.
- Score breakdown: `availability_score` (0–35) + `duration_score` (0–25) + `fare_score` (0–20) + `reliability_score` (0–20) + `transfer_penalty` (`0` direct, `-2` same-train split, `-8` 1-hop, `-11` night-switch 1-hop), clamped to `[0, 100]`.
- Supported `sort_by` modes: `recommended`, `fastest`, `cheapest`, `safest`.

## Simulated Data & Adapter Pattern

- **Honest data label:** All schedules, availability snapshots (`CNF` / `RAC` / `WL` + `GNWL` / `PQWL`), and seasonal delay profiles (`normal` / `fog`) are **simulated** from a deterministic corridor seed (`data_source: "simulated_corridor_seed"`).
- **Pluggable `DataSource` adapter:** `backend/app/adapters/base.py` defines an abstract interface (`get_stations`, `get_trains`, `get_train`, `find_direct_trains`, `get_availability`, `get_delay_profile`). Day 1 ships `SimulatorAdapter` (`backend/app/adapters/simulator.py`), allowing a future live provider adapter to drop in behind `DATA_ADAPTER` without changing API routes or downstream routing logic.
- **Deterministic availability:** `SimulatorAdapter` hashes `(SEED_RANDOM_STATE, train_no, from_code, to_code, travel_class, travel_date)` using SHA-256 and applies weekday/weekend/festival rush adjustments so identical queries always return identical results across restarts.

## Corridor Summary

- **Stations (24):** Delhi–Patna–Howrah mainline (`NDLS`, `ANVT`, `GZB`, `ALJN`, `TDL`, `ETW`, `CNB`, `PRYJ`, `DDU`, `BXR`, `ARA`, `PNBE`, `MKA`, `KIUL`, `JAJ`, `JSME`, `ASN`, `DGR`, `BWN`, `HWH`) plus the Sahibganj loop branch east of `KIUL` (`JMP`, `BGP`, `SBG`, `MLDT`).
- **Trains (34):** Mix of `Rajdhani`, `Vande Bharat`, `Superfast`, and `Mail/Express` services in both directions, including overnight trains crossing midnight (`day_offset` rollover), mainline and loop-branch services, and per-train `normal` / `fog` delay metrics (`median_min`, `p90_min`).
- **Seed file:** `backend/data/corridor_seed.json` (generated by `backend/scripts/seed_corridor.py`).

## Project Structure

```text
rail-split-router/
├── .gitignore
├── README.md
└── backend/
    ├── .env.example
    ├── requirements.txt
    ├── data/
    │   └── corridor_seed.json
    ├── scripts/
    │   └── seed_corridor.py
    ├── app/
    │   ├── __init__.py
    │   ├── main.py
    │   ├── models.py
    │   ├── utils.py
    │   ├── adapters/
    │   │   ├── __init__.py
    │   │   ├── base.py
    │   │   └── simulator.py
    │   └── engine/
    │       ├── __init__.py
    │       ├── delay_risk.py
    │       └── router.py
    └── tests/
        ├── test_day1_seed.py
        └── test_day2_routing.py
```

## WSL Ubuntu Setup, Run & Test Commands

Run all commands inside **native WSL Ubuntu** at `~/Projects/rail-split-router`:

```bash
cd ~/Projects/rail-split-router/backend

# 1. Create virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. (Optional) copy env template
cp .env.example .env

# 3. Generate deterministic corridor seed dataset
python scripts/seed_corridor.py

# 4. Run validation tests
pytest -v

# 5. Start the API server
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Once running, open Swagger UI at `http://127.0.0.1:8000/docs`.

### Example Queries

```bash
curl http://127.0.0.1:8000/health
curl "http://127.0.0.1:8000/stations?q=patna"
curl "http://127.0.0.1:8000/trains?train_type=Rajdhani"
curl "http://127.0.0.1:8000/trains/12310"
curl "http://127.0.0.1:8000/routes/direct?source=NDLS&dest=PNBE&date=2026-12-25&travel_class=3A"
curl "http://127.0.0.1:8000/routes/search?source=NDLS&dest=BGP&date=2026-12-25&travel_class=3A&season=fog"
curl "http://127.0.0.1:8000/routes/search?source=NDLS&dest=HWH&date=2026-12-25&travel_class=3A&avoid_night_switch=true&senior_friendly=true"
```
