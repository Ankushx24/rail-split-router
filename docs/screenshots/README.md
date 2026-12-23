# Screenshots Guide

Capture these 3 screenshots manually after running the app locally (`docker compose up` at `http://localhost:8080` or Vite dev server at `http://127.0.0.1:5173`) and save them in this directory (`docs/screenshots/`):

| Filename | Suggested View & Framing |
| --- | --- |
| `corridor-search.png` | Full desktop view (`~1440×900`) showing the dark-slate header, `Simulated Corridor · Adapter Ready` badge, **Demo Corridors** presets, search panel with `NDLS → BGP`, `3A`, and **Fog Season** selected, plus the results summary bar showing Direct / Split-Quota / 1-Hop counts. |
| `split-quota-comparison.png` | Close-up of an expanded `SPLIT_QUOTA_SAME_TRAIN` journey card next to a `TRANSFER_1HOP` card (showing the `+₹` telescopic fare delta badge, `0% miss risk` / `SAME_TRAIN` badge, per-leg `GNWL`/`PQWL` quota status, and the `0–100` score breakdown bars). |
| `monte-carlo-modal.png` | Open **Monte Carlo Delay Simulation** modal for a 1-hop transfer (e.g. inbound train `12310` in **Fog** season with `2000` or `5000` trials) showing the layover slider, KPI cards (`Analytical Miss %` vs `Simulated Miss %` and `Δ %`), the 15-minute delay histogram, and the layover sensitivity curve. |

## Adding Screenshots to `README.md`

Once the 3 PNG files exist in `docs/screenshots/`, paste and uncomment the snippet below inside `README.md` (kept commented here so `README.md` has no broken image links before capture):

```markdown
<!--
## Screenshots

![Corridor Search Dashboard](docs/screenshots/corridor-search.png)

![Split-Quota vs 1-Hop Comparison](docs/screenshots/split-quota-comparison.png)

![Monte Carlo Delay Simulation Modal](docs/screenshots/monte-carlo-modal.png)
-->
```
