# Interview Prep — Train Split-Quota & Delay-Aware Routing Engine

All details and numbers below come directly from this repository's source code and measured runs of `backend/scripts/bench_routing.py`.

## 30-Second Elevator Pitch

> "Rail Split Router is a full-stack Indian corridor routing engine built with FastAPI and React that solves a common booking problem: when a direct train is waitlisted (`WL`), it searches both **same-train split-quota stitching** (splitting into two `GNWL`/`PQWL` legs on the same physical run with zero missed-connection risk and transparent `+₹` telescopic fare delta) and **1-hop time-expanded transfers** across midnight rollovers. Every transfer leg is scored with a pure-stdlib **log-normal delay survival model** validated live by a deterministic **Monte Carlo simulator**, backed by a thread-safe TTL cache, pluggable `DataSource` adapter layer, Docker/Nginx setup, and Render + Vercel deployment configs. All timetables and availabilities are deterministically simulated — no IRCTC scraping."

## 60-Second Live Demo Script

1. **Frame the problem (10s):** Open the dashboard, point out the `Simulated Corridor · Adapter Ready` badge and `API Connected` indicator. Click the **`NDLS → BGP`** demo corridor chip (`3A`).
2. **Turn on Fog Season (10s):** Toggle **Delay Season Profile → Fog Season**. Highlight how the summary bar breaks down `Direct`, `Split-Quota`, and `1-Hop` options and widens North-East arrival delay risk.
3. **Highlight Split-Quota economics (15s):** Expand a `SPLIT_QUOTA_SAME_TRAIN` card. Call out:
   - Same physical train (`SAME_TRAIN`, `0.0%` missed-connection risk).
   - Independent `CNF`/`RAC` quotas on Leg 1 and Leg 2.
   - Transparent **`+₹` telescopic fare delta** caused by resetting distance slabs on Leg 2.
   - `0–100` score breakdown bars (`35` availability / `25` duration / `20` fare / `20` reliability / transfer penalty).
4. **Open Monte Carlo Modal on a 1-Hop Transfer (20s):** Click the simulation button on a `TRANSFER_1HOP` option (e.g., train `12310`). Drag the **layover buffer slider** (`15m → 180m`) and switch `2000 → 5000` trials to show the empirical histogram bars shifting from miss (red) to safe (green) and `Simulated Miss %` tracking `Analytical Miss %`.
5. **Close on engineering rigor (5s):** Mention the `X-Process-Time-Ms` header, in-memory TTL cache stats on `/health`, `smoke_check.py`, CI pipeline, and `ExternalApiAdapterStub` returning structured HTTP `501` for future licensed API integration.

## Measured Benchmark Reference

Captured in WSL Ubuntu via `backend/.venv/bin/python scripts/bench_routing.py` (`Python 3.12.3 | Linux x86_64 | cold_runs=20, warm_runs=50, cache_ttl_sec=60.0, cache_max_size=256`, FastAPI `TestClient` in-process HTTP round-trip, `date=2026-12-25`):

| Workload | Cold Median (ms) | Cold p95 (ms) | Warm Median (ms) | Warm p95 (ms) | Speedup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Search `NDLS → BGP` (3A, fog) | 15.02 | 16.40 | 6.12 | 7.07 | 2.5x |
| Search `NDLS → HWH` (3A, fog) | 13.45 | 15.23 | 5.92 | 6.87 | 2.3x |
| Search `NDLS → PNBE` (3A, fog) | 23.44 | 31.97 | 6.17 | 7.30 | 3.8x |
| Search `PNBE → HWH` (3A, normal) | 12.63 | 13.77 | 6.03 | 7.25 | 2.1x |
| Simulate `12310` (fog, 60m, 2000 trials) | 8.90 | 9.91 | 5.87 | 6.60 | 1.5x |
| Simulate `12310` (fog, 60m, 5000 trials) | 12.43 | 13.63 | 5.78 | 6.64 | 2.2x |

*Note:* Warm latencies include ~5.8–6.2 ms of FastAPI `TestClient` in-process HTTP/JSON serialization overhead; cache hits bypass routing graph expansion and Monte Carlo sampling completely.

## 10 Likely Interview Cross-Questions

### 1. Why a time-expanded graph approach instead of plain static Dijkstra?
Plain Dijkstra on a station graph ignores departure times, `days_of_run`, midnight rollovers (`day_offset`), and layover constraints. A train arriving at `KIUL` at `23:40` can only connect to trains departing on the next calendar day within `[min_layover_min, max_layover_min]`. In `RoutingEngine` (`backend/app/engine/router.py`), outgoing `(hub -> dest)` leg templates are pre-indexed by hub and dynamically expanded across `(hub_code, calendar_date)` covering `travel_date`, `travel_date + 1 day`, and any extra day rollover caused by late arrivals plus `max_layover_min`, computing exact layover minutes from absolute timestamps (`day_offset * 1440 + min`).

### 2. Why does same-train split-quota have zero transfer-miss risk?
Because Leg 1 (`source -> pivot`) and Leg 2 (`pivot -> dest`) are booked on the **same physical train run** (`same_train = True`). Even if the train runs 3 hours late in fog, the passenger stays on board—there is no second train to miss. That's why `same_train_delay_risk()` assigns `risk_tier = "SAME_TRAIN"` and `miss_probability = 0.0`, and why `avoid_night_switch` retains same-train splits (with a warning) instead of discarding them. Only splits whose combined `PAIR_TIER` strictly improves over the direct `DIRECT_TIER` are kept (capped at `MAX_SPLIT_PIVOTS_PER_TRAIN = 2`).

### 3. Why does splitting a ticket cost more? Explain the telescopic fare difference.
Indian Railways fares are telescopic—per-km rates drop across distance slabs (`<= 500 km`, `501–1000 km`, `> 1000 km`). In `estimate_telescopic_fare()` (`backend/app/utils.py`), each leg is priced independently with its own slab, train-type supplement, ₹5 rounding, and class minimum fare floor (`SL`: ₹145, `3A`: ₹505, `2A`: ₹710, `CC`: ₹395). Splitting resets Leg 2 back to the highest per-km slab, so we surface the exact delta: $\Delta F_{\text{split}} = (F(\text{leg}_1) + F(\text{leg}_2)) - F(\text{direct})$.

### 4. Why model fog delays with a log-normal `(p50, p90)` fit instead of a normal distribution?
Train delays are **non-negative and right-skewed** (especially in winter fog: most delays cluster moderately, with a long tail of severe delays). A normal distribution puts mass on negative delays and underestimates the tail. With two-point log-normal parameterization anchored at `(median_min, p90_min)` and $Z_{90} = \Phi^{-1}(0.90) \approx 1.2815515655$:
$$\mu = \ln(m), \qquad \sigma = \frac{\ln(p_{90}) - \ln(m)}{Z_{90}}$$
samples are strictly positive and capture heavy right tails with zero external dependencies (pure stdlib `math.erf` and `random.gauss`). Degenerate inputs (`layover_min <= 0`, `median_min <= 0`, `p90_min <= median_min`) are guarded explicitly without domain errors.

### 5. If you already have the closed-form analytical survival function, why also build Monte Carlo simulation?
The analytical survival function $P(\text{delay} > L) = 1 - \Phi((\ln L - \mu)/\sigma)$ is $O(1)$ and used during ranking in `router.py`. The Monte Carlo simulator (`monte_carlo.py`) serves three concrete roles: (1) it independently validates the analytical formula (`abs_diff = |sim - exact|`, verified `<= 0.05` at `4000` trials in `smoke_check.py`), (2) it generates empirical delay histograms (12 regular 15-minute bins over `[0, 180)` + `180+`) and sample percentiles (`p50`, `p75`, `p90`, `p95`, `max`) that are intuitive in the interactive UI, and (3) it provides a deterministic (`seed`) simulation harness that can later accept non-closed-form delay models without changing the API contract.

### 6. How did you choose and justify the `0–100` scoring weights and trade-offs?
Availability gets the largest weight (`35`: `avg_conf * 29 + status_bonus` with `CNF=6`, `RAC=2`, `WL=0`) because a cheap, fast waitlisted ticket doesn't guarantee travel. Duration (`25`), fare (`20`), and reliability (`20`, `20 * (1 - miss_probability)`) are min-max normalized relative to the current filtered candidate set, minus strategy penalties (`0` direct, `-2` same-train split, `-8` 1-hop, `-11` 1-hop night switch `[23:00, 05:00)`). Trade-off: relative min-max scoring adapts well across corridors of different lengths, though scores shouldn't be compared across *different* search queries—which is why users can also switch to `fastest`, `cheapest`, or `safest` sorting and inspect the full score breakdown on every card.

### 7. Walk through your TTL cache design: thread safety, key normalization, and eviction.
`TTLCache` (`backend/app/cache.py`) uses pure-stdlib `OrderedDict` protected by a single `threading.Lock` (no Redis dependency for a single-process deployment). `make_cache_key()` serializes normalized parameters with `json.dumps(..., sort_keys=True, separators=(",", ":"))` so reordered or differently cased queries (`ndls`/`NDLS`, `FOG`/`fog`) hit the same entry. Caching runs **after** request validation so 400s and 404s are never cached. On access, expired entries are dropped lazily; when full (`max_size`, default `256`), expired entries are purged first and then the oldest-inserted entry is evicted (FIFO). `CACHE_TTL_SEC=0` disables caching cleanly, and `/health` exposes live `{ entries, hits, misses, hit_rate, ttl_sec, max_size }`.

### 8. Why use a `DataSource` adapter pattern and keep `ExternalApiAdapterStub` returning HTTP `501`?
It decouples the routing engine, risk math, and FastAPI layer from where timetables, availability, and delay stats originate (`backend/app/adapters/base.py`). `DATA_ADAPTER=simulator` uses `SimulatorAdapter`; `DATA_ADAPTER=external_stub` instantiates `ExternalApiAdapterStub`, which validates env contract expectations (`EXTERNAL_API_BASE_URL`, `EXTERNAL_API_KEY`, `EXTERNAL_API_TIMEOUT_SEC`) and raises `NotImplementedError`, caught by a FastAPI exception handler that returns structured HTTP `501` JSON (`error`, `adapter`, `detail`). Unknown `DATA_ADAPTER` names fail fast at startup with `ValueError`. Swapping in a licensed rail API only requires implementing the 6 `DataSource` methods with rate-limiting and retry guards.

### 9. How does Nginx `/api/` proxying differ from CORS, and why do you support both?
In Docker Compose (`docker-compose.yml`), the React app is compiled with `VITE_API_BASE_URL=/api` and served by Nginx on `localhost:8080`. Nginx strips `/api/` and proxies internally to `http://backend:8000/`, making browser requests **same-origin**—so CORS preflights aren't needed there. In local dev (`5173 -> 8000`) and split cloud hosting (Vercel frontend -> Render backend), requests are **cross-origin**, so `backend/app/main.py` parses a comma-separated `CORS_ORIGINS` env var (`parse_cors_origins()`, stripping trailing slashes and rejecting wildcard `*`), defaulting to `http://localhost:5173,http://127.0.0.1:5173`. Both deployment modes share the same security headers (`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`) in `frontend/nginx.conf` and `frontend/vercel.json`.

### 10. Why simulated data instead of scraping IRCTC?
Scraping IRCTC violates terms of service, breaks behind anti-bot/CAPTCHA controls, and makes a portfolio demo brittle and dishonest. Instead, `corridor_seed.json` models a realistic 24-station, 34-train Delhi–Patna–Howrah mainline + Bhagalpur/Sahibganj loop corridor with deterministic SHA-256-seeded availability snapshots (`GNWL`/`PQWL` quotas) and seasonal delay profiles (`normal` vs `fog`). The `data_source: "simulated_corridor_seed"` flag and disclaimer are surfaced in both API payloads and the UI header/footer, while `ExternalApiAdapterStub` documents the exact contract for a licensed API.

## Resume Bullets (Strictly Grounded in Measured Results)

- Built **Rail Split Router**, a full-stack delay-aware railway routing engine (**FastAPI, React, Vite, Tailwind CSS, Recharts**) implementing `DIRECT`, same-train split-quota stitching (with telescopic fare-slab deltas), and midnight-safe 1-hop time-expanded routing over a 24-station, 34-train corridor with constraint filters (`avoid_night_switch`, `senior_friendly`, `confirmed_only`).
- Implemented a pure-stdlib two-point log-normal delay-risk survival model paired with a deterministic **Monte Carlo simulator** (`500–10,000` trials, 15-minute histograms, and layover sensitivity curves), validated via automated `TestClient` smoke checks (`abs_diff <= 0.05` at `4,000` trials).
- Hardened and packaged the API with a thread-safe bounded FIFO **TTL cache**, `X-Process-Time-Ms` latency middleware, pluggable `DataSource` adapter layer, Docker/Nginx proxy, GitHub Actions CI, and Render/Vercel configs — reducing median in-process routing search latency from **12.63–23.44 ms (cold)** to **5.92–6.17 ms (warm, 2.1x–3.8x speedup)** and 5,000-trial simulation from **12.43 ms** to **5.78 ms (2.2x)**.
