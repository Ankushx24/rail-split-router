# Architecture — Train Split-Quota & Delay-Aware Routing Engine

## System Architecture

```mermaid
flowchart LR
    UI["React + Vite Dashboard<br/>(Tailwind CSS + Recharts)"]
    NGINX["Nginx Reverse Proxy<br/>(/api/ -> backend:8000/)"]
    API["FastAPI Service<br/>(X-Process-Time-Ms Middleware)"]
    CACHE["In-Memory TTLCache<br/>(Thread-Safe FIFO, Stdlib)"]
    ENGINE["Routing & Risk Engine<br/>(router.py / delay_risk.py / monte_carlo.py)"]
    ADAPTER["DataSource Interface<br/>(adapters/base.py)"]
    SIM["SimulatorAdapter<br/>(corridor_seed.json)"]
    STUB["ExternalApiAdapterStub<br/>(Live API Contract, HTTP 501)"]

    UI -->|"HTTP GET /api/*"| NGINX
    NGINX -->|"Strip /api/ prefix"| API
    API <-->|"Canonical key lookup<br/>(/routes/search, /routes/simulate)"| CACHE
    API --> ENGINE
    ENGINE --> ADAPTER
    ADAPTER -->|"DATA_ADAPTER=simulator (default)"| SIM
    ADAPTER -.->|"DATA_ADAPTER=external_stub"| STUB
```

In local development, Vite runs on `http://127.0.0.1:5173` and calls FastAPI directly at `http://127.0.0.1:8000`. In Docker Compose, the React bundle is compiled with `VITE_API_BASE_URL=/api` and served by Nginx on `http://localhost:8080`, which proxies `/api/` to `http://backend:8000/` on the internal `rail-net` bridge network while adding `gzip` compression and security headers (`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`).

## Core Components

### 1. API Layer, Observability & Caching (`backend/app/main.py`, `backend/app/cache.py`)

- **Latency middleware:** Every HTTP response (including errors) carries `X-Process-Time-Ms` rounded to 2 decimals via `time.perf_counter()`.
- **Bounded FIFO TTL cache:** Pure-stdlib `OrderedDict` guarded by `threading.Lock` with configurable `CACHE_TTL_SEC` (default `60`, set `0` to disable) and `CACHE_MAX_SIZE` (default `256`).
  - Uses canonical normalized JSON keys (`make_cache_key`) so query parameter order and casing (`ndls` vs `NDLS`, `FOG` vs `fog`) share the same entry.
  - Wired into `GET /routes/search` and `GET /routes/simulate` after request validation so invalid parameters and 404s are never cached.
  - Exposes live `{ entries, hits, misses, hit_rate, ttl_sec, max_size }` inside `GET /health`.
- **Pluggable adapter factory:** `DATA_ADAPTER=simulator` (default) instantiates `SimulatorAdapter`; `DATA_ADAPTER=external_stub` instantiates `ExternalApiAdapterStub`, returning HTTP `501` with structured error JSON (`error`, `adapter`, `detail`) on adapter-backed routes. Unknown adapter values fail fast at startup with `ValueError`.

### 2. Time-Expanded 1-Hop Routing (`backend/app/engine/router.py`)

`RoutingEngine.search(...)` generates three journey strategies over any `DataSource`:

1. **`DIRECT`:** Trains operating `source -> dest` on `travel_date` (`travel_date.strftime("%a") in train.days_of_run`) supporting `travel_class`.
2. **`SPLIT_QUOTA_SAME_TRAIN`:** Evaluated when a direct train is not already `CNF`. For every intermediate pivot stop `p` along the same physical run:
   - Leg 1 queries `(source -> p)` on `travel_date`.
   - Leg 2 queries `(p -> dest)` on `travel_date + (p.day_offset - source.day_offset)` without re-filtering `days_of_run`.
   - Only kept if the pair tier strictly improves on the direct tier (`DIRECT_TIER = {CNF: 0, RAC: 2, WL: 5}`; `PAIR_TIER = {(CNF,CNF): 0, (CNF,RAC)/(RAC,CNF): 1, (RAC,RAC): 2, (CNF,WL)/(WL,CNF): 3, (RAC,WL)/(WL,RAC): 4, (WL,WL): 5}`).
   - Retains up to `MAX_SPLIT_PIVOTS_PER_TRAIN = 2` ranked pivots per train with `same_train = True` and `delay_risk.risk_tier = "SAME_TRAIN"`.
3. **`TRANSFER_1HOP`:** Pre-indexes outgoing `(hub -> dest)` leg templates keyed by hub station, then dynamically expands departures by `(hub_code, calendar_date)` covering `travel_date`, `travel_date + 1 day`, and any further day rollover required by overnight leg-1 arrivals plus `max_layover_min`:
   $$\text{layover\_min} = \text{dep}_2^{\text{abs}} - \text{arr}_1^{\text{abs}}, \quad \text{min\_layover\_min} \le \text{layover\_min} \le \text{max\_layover\_min}$$
   Deduplicates `(train1, hub, train2)` triples keeping the shortest valid layover, and excludes `train1 == train2`.

Constraint filters:
- **`avoid_night_switch`:** Removes `TRANSFER_1HOP` journeys where hub arrival or leg-2 departure falls in `[23:00, 05:00)` (`same-train` splits are retained with a warning).
- **`senior_friendly`:** Removes `TRANSFER_1HOP` journeys with `layover_min < 60`, intermediate hub halt `< 5 min` (originating/terminating `halt_min == 0` is exempt), or `risk_tier == "HIGH"`.
- **`confirmed_only`:** Keeps only journeys where every leg has status `CNF`.

### 3. Telescopic Fare Estimation & Split Delta (`backend/app/utils.py`)

Each leg fare is computed independently from distance slabs (`<= 500 km`, `501–1000 km`, `> 1000 km`), class rate (INR/km), train-type supplement, rounding to the nearest ₹5, and a class minimum fare floor:

| Class | `<= 500 km` | `501–1000 km` | `> 1000 km` | Min Fare (INR) |
| --- | ---: | ---: | ---: | ---: |
| `SL` | 0.62 | 0.56 | 0.50 | 145 |
| `3A` | 1.65 | 1.48 | 1.32 | 505 |
| `2A` | 2.35 | 2.12 | 1.90 | 710 |
| `CC` | 1.55 | 1.42 | 1.30 | 395 |

For split-quota tickets, splitting resets the telescopic distance slab on leg 2, producing a transparent fare delta:

$$\Delta F_{\text{split}} = \bigl(F(\text{leg}_1) + F(\text{leg}_2)\bigr) - F(\text{direct})$$

### 4. Analytical Log-Normal Delay Risk vs Monte Carlo (`delay_risk.py`, `monte_carlo.py`)

Both modules use pure Python stdlib (`math`, `random`) and share the exact same two-point log-normal parameterization anchored at the train's seasonal `(median_min, p90_min)` with $Z_{90} = \Phi^{-1}(0.90) \approx 1.2815515655$:

$$\mu = \ln(m), \qquad \sigma = \frac{\ln(p_{90}) - \ln(m)}{Z_{90}}$$

- **Analytical survival function (`assess_delay_risk`):**
  $$P(\text{delay} > L) = 1 - \Phi\!\left(\frac{\ln(L) - \mu}{\sigma}\right), \qquad \Phi(z) = \frac{1}{2}\left(1 + \operatorname{erf}\!\left(\frac{z}{\sqrt{2}}\right)\right)$$
  Risk tiers: `LOW` (`< 0.10`), `MEDIUM` (`0.10` to `< 0.30`), `HIGH` (`>= 0.30`), and `SAME_TRAIN` (`0.0` miss probability). Degenerate inputs (`layover_min <= 0`, `median_min <= 0`, `p90_min <= median_min`) are handled explicitly without domain errors.
- **Monte Carlo validation (`simulate_transfer_delay`):**
  Draws `trials` deterministic samples (API range `500..10000`, default `2000`) via `X_i = exp(rng.gauss(mu, sigma))` using `random.Random(seed)`, computes empirical `simulated_miss_prob = (1/N) * sum(I(X_i > L))`, reports `abs_diff = |simulated_miss_prob - analytical_miss_prob|`, percentiles (`p50`, `p75`, `p90`, `p95`, `max`), a 13-bin histogram (twelve 15-minute bins over `[0, 180)` plus `180+`), and a layover sensitivity curve over `[15, 30, 45, 60, 90, 120, 150, 180, 240]` minutes.

### 5. Transparent 0–100 Scoring Model (`backend/app/engine/router.py`)

Each candidate journey is scored relative to the filtered candidate set:

| Component | Range | Exact Formula |
| --- | ---: | --- |
| `availability_score` | `0..35` | `min(35, max(0, avg_conf * 29 + status_bonus))`, where `status_bonus` = `6` (`CNF`), `2` (`RAC`), `0` (`WL`) based on worst leg |
| `duration_score` | `0..25` | `25 * (1 - (dur - min_dur) / (max_dur - min_dur))` (`25` if `max_dur == min_dur`) |
| `fare_score` | `0..20` | `20 * (1 - (fare - min_fare) / (max_fare - min_fare))` (`20` if `max_fare == min_fare`) |
| `reliability_score` | `0..20` | `20 * (1 - miss_probability)` |
| `transfer_penalty` | `-11..0` | `0` (`DIRECT`), `-2` (`SPLIT_QUOTA_SAME_TRAIN`), `-8` (`TRANSFER_1HOP`), `-11` (`TRANSFER_1HOP` night switch) |

Final score: `clamp(availability_score + duration_score + fare_score + reliability_score + transfer_penalty, 0.0, 100.0)` rounded to 2 decimal places.

## Data Honesty Disclaimer

All schedules (`corridor_seed.json`), seat availability snapshots (`CNF` / `RAC` / `WL` with `GNWL` / `PQWL` quotas), and seasonal delay metrics (`normal` vs `fog`) are **simulated** deterministically via SHA-256 hashing of `(SEED_RANDOM_STATE, train_no, from_code, to_code, travel_class, travel_date)`. This repository does **not** scrape IRCTC or claim live Indian Railways availability. Integrating a licensed provider requires subclassing `DataSource` (see `backend/app/adapters/external_api_stub.py`) and supplying `EXTERNAL_API_BASE_URL` and `EXTERNAL_API_KEY` with rate-limiting and retry guards.
