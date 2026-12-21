"""Pure-stdlib deterministic Monte Carlo log-normal delay simulator."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from app.engine.delay_risk import Z_90, assess_delay_risk
from app.models import HistogramBin, LayoverSensitivityPoint, RiskTier, Season

DEFAULT_LAYOVER_SWEEP: tuple[int, ...] = (15, 30, 45, 60, 90, 120, 150, 180, 240)
HISTOGRAM_BIN_WIDTH_MIN = 15
HISTOGRAM_MAX_EDGE_MIN = 180
HISTOGRAM_REGULAR_BINS = HISTOGRAM_MAX_EDGE_MIN // HISTOGRAM_BIN_WIDTH_MIN  # 12 bins: 0-15 .. 165-180


@dataclass(frozen=True)
class MonteCarloResult:
    simulated_miss_prob: float
    analytical_miss_prob: float
    abs_diff: float
    risk_tier: RiskTier
    risk_reason: str
    p50_min: float
    p75_min: float
    p90_min: float
    p95_min: float
    max_sample_min: float
    histogram: list[HistogramBin]
    layover_sensitivity: list[LayoverSensitivityPoint]


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Linear-interpolated percentile over a non-empty sorted list."""
    n = len(sorted_values)
    if n == 1:
        return round(sorted_values[0], 1)
    rank = (pct / 100.0) * (n - 1)
    lo = math.floor(rank)
    hi = min(n - 1, lo + 1)
    frac = rank - lo
    value = sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])
    return round(value, 1)


def _generate_delay_samples(
    median_min: float,
    p90_min: float,
    trials: int,
    seed: int,
) -> list[float]:
    """Generate deterministic delay samples (minutes) from the two-point log-normal fit."""
    if median_min <= 0 and p90_min <= 0:
        return [0.0] * trials

    if median_min <= 0 and p90_min > 0:
        effective_median = min(1.0, p90_min * 0.5)
        mu = math.log(effective_median)
        sigma = (math.log(p90_min) - mu) / Z_90
        rng = random.Random(seed)
        return [math.exp(rng.gauss(mu, sigma)) for _ in range(trials)]

    if p90_min <= median_min:
        point_mass = float(median_min)
        return [point_mass] * trials

    mu = math.log(median_min)
    sigma = (math.log(p90_min) - mu) / Z_90
    rng = random.Random(seed)
    return [math.exp(rng.gauss(mu, sigma)) for _ in range(trials)]


def _build_histogram(samples: list[float], trials: int) -> list[HistogramBin]:
    """Bucket samples into 15-minute bins over [0, 180) plus a 180+ overflow bin."""
    counts = [0] * (HISTOGRAM_REGULAR_BINS + 1)
    for sample in samples:
        if sample >= HISTOGRAM_MAX_EDGE_MIN:
            counts[HISTOGRAM_REGULAR_BINS] += 1
        elif sample <= 0:
            counts[0] += 1
        else:
            idx = min(
                HISTOGRAM_REGULAR_BINS - 1,
                math.floor(sample / HISTOGRAM_BIN_WIDTH_MIN),
            )
            counts[idx] += 1

    bins: list[HistogramBin] = []
    cumulative_count = 0
    for idx in range(HISTOGRAM_REGULAR_BINS):
        start_min = idx * HISTOGRAM_BIN_WIDTH_MIN
        end_min = start_min + HISTOGRAM_BIN_WIDTH_MIN
        count = counts[idx]
        cumulative_count += count
        pct = round((count / trials) * 100.0, 2)
        cumulative_pct = round((cumulative_count / trials) * 100.0, 2)
        bins.append(
            HistogramBin(
                label=f"{start_min}-{end_min}",
                start_min=start_min,
                end_min=end_min,
                count=count,
                pct=pct,
                cumulative_pct=cumulative_pct,
            )
        )

    overflow_count = counts[HISTOGRAM_REGULAR_BINS]
    cumulative_count += overflow_count
    bins.append(
        HistogramBin(
            label=f"{HISTOGRAM_MAX_EDGE_MIN}+",
            start_min=HISTOGRAM_MAX_EDGE_MIN,
            end_min=None,
            count=overflow_count,
            pct=round((overflow_count / trials) * 100.0, 2),
            cumulative_pct=round((cumulative_count / trials) * 100.0, 2),
        )
    )
    return bins


def simulate_transfer_delay(
    median_min: float,
    p90_min: float,
    layover_min: int,
    trials: int = 2000,
    seed: int = 42,
    *,
    season: Season = "normal",
    layover_sweep: tuple[int, ...] = DEFAULT_LAYOVER_SWEEP,
) -> MonteCarloResult:
    """Run a deterministic Monte Carlo delay simulation and compare with analytical risk."""
    if trials < 1:
        raise ValueError("trials must be >= 1")

    samples = _generate_delay_samples(
        median_min=median_min,
        p90_min=p90_min,
        trials=trials,
        seed=seed,
    )
    sorted_samples = sorted(samples)

    misses = sum(1 for sample in samples if sample > layover_min)
    simulated_miss_prob = round(misses / trials, 4)

    analytical = assess_delay_risk(
        median_min=median_min,
        p90_min=p90_min,
        layover_min=layover_min,
        season=season,
    )
    abs_diff = round(abs(simulated_miss_prob - analytical.miss_probability), 4)

    histogram = _build_histogram(samples, trials)

    sensitivity: list[LayoverSensitivityPoint] = []
    for sweep_layover in layover_sweep:
        sweep_analytical = assess_delay_risk(
            median_min=median_min,
            p90_min=p90_min,
            layover_min=sweep_layover,
            season=season,
        )
        sweep_misses = sum(1 for sample in samples if sample > sweep_layover)
        sweep_sim = round(sweep_misses / trials, 4)
        sensitivity.append(
            LayoverSensitivityPoint(
                layover_min=sweep_layover,
                analytical_miss_prob=sweep_analytical.miss_probability,
                simulated_miss_prob=sweep_sim,
            )
        )

    return MonteCarloResult(
        simulated_miss_prob=simulated_miss_prob,
        analytical_miss_prob=analytical.miss_probability,
        abs_diff=abs_diff,
        risk_tier=analytical.risk_tier,
        risk_reason=analytical.risk_reason,
        p50_min=_percentile(sorted_samples, 50.0),
        p75_min=_percentile(sorted_samples, 75.0),
        p90_min=_percentile(sorted_samples, 90.0),
        p95_min=_percentile(sorted_samples, 95.0),
        max_sample_min=round(sorted_samples[-1], 1),
        histogram=histogram,
        layover_sensitivity=sensitivity,
    )
