"""Stage 5 — the three parallel pooling engines (PRD B6) plus the meta-learner.

* **Engine 1 — linear opinion pool** (Vincentization): ``Q̄(p) = Σ w_m Q_m(p)``.
* **Engine 2 — log-space geometric pool**: ``V = Π V_m^{w_m}``.
* **Engine 3 — Bayesian Model Averaging**: posterior weights and the mixture
  posterior predictive ``F_agg(x) = Σ w_m F_m(x)``.
* **Engine 4 — supervised meta-learner (stacking)** when ≥200 labelled
  outcomes exist.

Engine selection follows ``choose_engine`` verbatim (PRD B6).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.ensemble.outliers import weighted_median

#: z for the 80 % interval when fitting a lognormal to p10/p90.
Z80 = 1.2815515655446004


@dataclass(slots=True)
class PooledDistribution:
    """The output of a pooling engine."""

    algorithm: str
    point: float
    quantiles: dict[str, float]
    weights: dict[str, float]
    detail: dict[str, float | str | int]


# --- helpers ----------------------------------------------------------------


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _fit_lognormal(quantiles: dict[str, float]) -> tuple[float, float] | None:
    """Fit ``(mu, sigma)`` of a lognormal from the p10/p50/p90 of a brief."""

    p10 = quantiles.get("p10")
    p50 = quantiles.get("p50")
    p90 = quantiles.get("p90")
    if not p10 or not p50 or not p90 or p10 <= 0 or p50 <= 0 or p90 <= 0:
        return None
    mu = math.log(p50)
    sigma = (math.log(p90) - math.log(p10)) / (2 * Z80)
    if sigma <= 0:
        return None
    return mu, sigma


def _lognormal_quantile(mu: float, sigma: float, q: float) -> float:
    from statistics import NormalDist

    z = NormalDist().inv_cdf(q)
    return math.exp(mu + sigma * z)


# --- Engine 1: linear opinion pool -----------------------------------------


def linear_pool(
    points: list[float], quantiles: list[dict[str, float]], weights: list[float]
) -> PooledDistribution:
    """Vincentization: average the quantiles point-by-point."""

    if not points:
        return PooledDistribution("linear_pool", 0.0, {}, {}, {"n_methods": 0})

    total = sum(weights) or 1.0
    pooled: dict[str, float] = {}
    for key in ("p10", "p25", "p50", "p75", "p90"):
        values = [q.get(key) for q in quantiles if q.get(key) is not None]
        if len(values) != len(points):
            continue
        pooled[key] = sum(v * w for v, w in zip(values, weights, strict=False)) / total

    point = sum(p * w for p, w in zip(points, weights, strict=False)) / total
    return PooledDistribution(
        algorithm="linear_pool",
        point=point,
        quantiles=pooled or {"p50": point},
        weights={},
        detail={"n_methods": len(points)},
    )


# --- Engine 2: log-space geometric pool -------------------------------------


def geometric_pool(
    points: list[float], quantiles: list[dict[str, float]], weights: list[float]
) -> PooledDistribution:
    """``ln V_agg = Σ w_m ln V_m`` — appropriate for right-skewed, positive values."""

    if not points:
        return PooledDistribution("geometric_pool", 0.0, {}, {}, {"n_methods": 0})
    total = sum(weights) or 1.0
    log_point = (
        sum(math.log(max(p, 1e-9)) * w for p, w in zip(points, weights, strict=False)) / total
    )
    point = math.exp(log_point)

    pooled: dict[str, float] = {}
    for key in ("p10", "p25", "p50", "p75", "p90"):
        logs: list[float] = []
        matched_weights: list[float] = []
        for quantiles_item, weight in zip(quantiles, weights, strict=False):
            value = quantiles_item.get(key)
            if value is None or float(value) <= 0:
                continue
            logs.append(math.log(float(value)))
            matched_weights.append(weight)
        if not logs:
            continue
        weight_total = sum(matched_weights) or 1.0
        pooled[key] = math.exp(
            sum(log_value * w for log_value, w in zip(logs, matched_weights, strict=False))
            / weight_total
        )

    return PooledDistribution(
        algorithm="geometric_pool",
        point=point,
        quantiles=pooled or {"p50": point},
        weights={},
        detail={"n_methods": len(points)},
    )


# --- Engine 3: Bayesian model averaging ------------------------------------


def bma_weights(
    scores: dict[str, float], log_likelihoods: dict[str, float] | None = None
) -> dict[str, float]:
    """Posterior weights ``w_m ∝ π_m·L_m`` with ``π_m ∝ exp(s_m)`` (PRD B6)."""

    log_likelihoods = log_likelihoods or {}
    log_prior = {method: score for method, score in scores.items()}
    log_posterior = {
        method: log_prior.get(method, 0.0) + log_likelihoods.get(method, 0.0)
        for method in log_prior
    }
    max_log = max(log_posterior.values()) if log_posterior else 0.0
    raw = {method: math.exp(value - max_log) for method, value in log_posterior.items()}
    total = sum(raw.values())
    if total <= 0:
        share = 1.0 / len(raw) if raw else 0.0
        return {method: share for method in raw}
    return {method: value / total for method, value in raw.items()}


def bma_mixture_quantiles(
    quantiles: list[dict[str, float]],
    weights: list[float],
    targets: tuple[float, ...] = (0.10, 0.50, 0.90),
) -> dict[str, float]:
    """Quantiles of the mixture of lognormals fitted to each brief's quantiles.

    This is the epistemic-uncertainty mechanism of PRD B12 principle 3:
    *"Disagreement is uncertainty — the interval must widen when methods
    conflict; BMA enforces this."*
    """

    components: list[tuple[float, float, float]] = []  # (mu, sigma, weight)
    for quantiles_item, weight in zip(quantiles, weights, strict=False):
        fitted = _fit_lognormal(quantiles_item)
        if fitted is None:
            continue
        mu, sigma = fitted
        components.append((mu, sigma, weight))

    if not components:
        return {}

    weight_total = sum(c[2] for c in components) or 1.0
    lo = min(math.exp(mu - 4 * sigma) for mu, sigma, _ in components)
    hi = max(math.exp(mu + 4 * sigma) for mu, sigma, _ in components)

    def mixture_cdf(x: float) -> float:
        if x <= 0:
            return 0.0
        log_x = math.log(x)
        total = 0.0
        for mu, sigma, weight in components:
            total += weight * _norm_cdf((log_x - mu) / sigma)
        return total / weight_total

    result: dict[str, float] = {}
    for target in targets:
        low, high = lo, hi
        for _ in range(200):
            mid = math.sqrt(low * high)
            if mixture_cdf(mid) < target:
                low = mid
            else:
                high = mid
        result[f"p{int(round(target * 100)):02d}"] = math.sqrt(low * high)
    return result


# --- Engine 4: supervised meta-learner --------------------------------------


def choose_engine(
    n_labeled: int,
    dispersion: float,
    method_mix: list[str],
    *,
    cv_score_ok: bool = True,
) -> str:
    """PRD B6 — verbatim algorithm selection."""

    if n_labeled >= 200 and cv_score_ok:
        return "stacking"
    if dispersion > 0.5 and len(method_mix) >= 4:
        return "bma"
    if method_mix and all(family == "market" for family in method_mix):
        return "geometric"
    return "linear_pool"


def build_meta_features(briefs, company: dict) -> np.ndarray:  # noqa: ANN001
    """Feature matrix for the stacking model (PRD B6, Engine 4).

    Features: per-method log-value, dispersion, data-quality vector, sector
    one-hot, log revenue, lifecycle stage, TV share, leverage.
    """

    rows: list[list[float]] = []
    values = [float(b.point) for b in briefs]
    log_values = [math.log(max(v, 1e-9)) for v in values]
    dispersion_value = float(np.std(log_values)) if len(log_values) > 1 else 0.0
    qualities = [float(b.data_quality) for b in briefs]
    tv_shares = [float((b.diagnostics or {}).get("tv_share") or 0.0) for b in briefs]

    feature_row: list[float] = (
        log_values
        + qualities
        + tv_shares
        + [
            dispersion_value,
            math.log(max(float(company.get("revenue") or 1.0), 1.0)),
            float(company.get("leverage") or 0.0),
        ]
    )
    for sector in ("Technology", "Financial", "Healthcare", "Utility", "Manufacturing"):
        feature_row.append(1.0 if company.get("sector") == sector else 0.0)
    rows.append(feature_row)
    return np.asarray(rows, dtype=float)


# --- reconciliation aggregates ---------------------------------------------


def aggregates(
    values: list[float], weights: list[float], *, all_multiple_based: bool = False
) -> dict[str, float | None]:
    """PRD B7 — the four aggregate point estimators."""

    if not values:
        return {
            "weighted_mean": None,
            "weighted_median": None,
            "geometric_mean": None,
            "harmonic_mean": None,
        }
    total = sum(weights) or 1.0
    mean = sum(v * w for v, w in zip(values, weights, strict=False)) / total
    median = weighted_median(values, weights)
    geometric = math.exp(
        sum(math.log(max(v, 1e-9)) * w for v, w in zip(values, weights, strict=False)) / total
    )
    harmonic: float | None = None
    if all_multiple_based:
        harmonic = total / sum((w / v) for v, w in zip(values, weights, strict=False) if v > 0)
    return {
        "weighted_mean": mean,
        "weighted_median": median,
        "geometric_mean": geometric,
        "harmonic_mean": harmonic,
    }
