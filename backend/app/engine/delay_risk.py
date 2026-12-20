"""Analytical log-normal delay-risk scorer using only the Python standard library."""

from __future__ import annotations

import math

from app.models import DelayRisk, RiskTier, Season

# Standard normal 90th-percentile quantile: Phi^{-1}(0.90)
Z_90 = 1.2815515655


def _normal_cdf(z: float) -> float:
    """Cumulative distribution function for N(0, 1)."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _classify_risk_tier(miss_probability: float) -> RiskTier:
    if miss_probability < 0.10:
        return "LOW"
    if miss_probability < 0.30:
        return "MEDIUM"
    return "HIGH"


def same_train_delay_risk(
    season: Season = "normal",
    *,
    inbound_median_min: int | None = None,
    inbound_p90_min: int | None = None,
    reason: str = "Same train — no transfer miss risk",
) -> DelayRisk:
    """Return a zero-miss-risk DelayRisk object for DIRECT or SPLIT_QUOTA_SAME_TRAIN journeys."""
    return DelayRisk(
        season=season,
        risk_tier="SAME_TRAIN",
        miss_probability=0.0,
        layover_min=None,
        inbound_median_min=inbound_median_min,
        inbound_p90_min=inbound_p90_min,
        effective_buffer_min=None,
        risk_reason=reason,
    )


def assess_delay_risk(
    median_min: float,
    p90_min: float,
    layover_min: int,
    season: Season = "normal",
) -> DelayRisk:
    """Compute P(delay > layover_min) via a two-point log-normal fit.

    Given median `m` and 90th percentile `p90`:
        mu = ln(m)
        sigma = (ln(p90) - ln(m)) / 1.2815515655
        miss_probability = 1 - Phi((ln(layover_min) - mu) / sigma)

    Degenerate inputs (`layover_min <= 0`, `median_min <= 0`, `p90_min <= median_min`)
    are handled safely without domain errors while preserving monotonicity.
    """
    effective_buffer_min = int(round(layover_min - p90_min))
    med_int = int(round(max(0.0, median_min)))
    p90_int = int(round(max(0.0, p90_min)))

    if layover_min <= 0:
        miss_probability = 1.0
        risk_tier: RiskTier = "HIGH"
        reason = (
            f"Layover {layover_min}m vs {season} p90 delay {p90_int}m "
            f"({effective_buffer_min:+d}m buffer) — non-positive layover guarantees missed transfer"
        )
    elif median_min <= 0 and p90_min <= 0:
        miss_probability = 0.0
        risk_tier = "LOW"
        reason = (
            f"Layover {layover_min}m vs negligible {season} p90 delay {p90_int}m "
            f"({effective_buffer_min:+d}m buffer)"
        )
    elif median_min <= 0 and p90_min > 0:
        # Clamp non-positive median to a small positive floor so log-normal stays smooth
        # and strictly monotonic while matching p90 at z = Z_90.
        effective_median = min(1.0, p90_min * 0.5)
        mu = math.log(effective_median)
        sigma = (math.log(p90_min) - mu) / Z_90
        z = (math.log(layover_min) - mu) / sigma
        miss_probability = round(min(1.0, max(0.0, 1.0 - _normal_cdf(z))), 4)
        risk_tier = _classify_risk_tier(miss_probability)
        reason = (
            f"Layover {layover_min}m vs {season} p90 delay {p90_int}m "
            f"({effective_buffer_min:+d}m buffer; median clamped from {median_min:g}m)"
        )
    elif p90_min <= median_min:
        # Zero-variance degenerate distribution centered at median_min.
        if layover_min < median_min:
            miss_probability = 1.0
        elif layover_min == median_min:
            miss_probability = 0.5
        else:
            miss_probability = 0.0
        risk_tier = _classify_risk_tier(miss_probability)
        reason = (
            f"Layover {layover_min}m vs degenerate {season} delay profile "
            f"(median {med_int}m, p90 {p90_int}m, {effective_buffer_min:+d}m buffer)"
        )
    else:
        mu = math.log(median_min)
        sigma = (math.log(p90_min) - mu) / Z_90
        z = (math.log(layover_min) - mu) / sigma
        raw_prob = 1.0 - _normal_cdf(z)
        miss_probability = round(min(1.0, max(0.0, raw_prob)), 4)
        risk_tier = _classify_risk_tier(miss_probability)
        reason = (
            f"Layover {layover_min}m vs {season} p90 delay {p90_int}m "
            f"({effective_buffer_min:+d}m buffer)"
        )

    return DelayRisk(
        season=season,
        risk_tier=risk_tier,
        miss_probability=miss_probability,
        layover_min=layover_min,
        inbound_median_min=med_int,
        inbound_p90_min=p90_int,
        effective_buffer_min=effective_buffer_min,
        risk_reason=reason,
    )
