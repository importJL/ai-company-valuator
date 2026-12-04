"""Stage 4 — outlier handling (PRD B5).

*"Shrink, never delete."* Winsorization clips extreme values in log space while
preserving the method's contribution; only hard-gated methods are dropped, and
those remain visible in the report with their reason (PRD B12 principle 2).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

MAD_SCALE = 1.4826
EPSILON = 1e-9


def weighted_median(values: Sequence[float], weights: Sequence[float]) -> float:
    """Weighted median — the robust point estimator used by the reconciler (PRD B7)."""

    if not values:
        return 0.0
    pairs = sorted(zip(values, weights, strict=False), key=lambda pair: pair[0])
    total = sum(weights)
    if total <= 0:
        return float(np.median(np.asarray(values, dtype=float)))
    cumulative = 0.0
    for value, weight in pairs:
        cumulative += weight
        if cumulative >= total / 2:
            return float(value)
    return float(pairs[-1][0])


def winsorize_log(values: Sequence[float], weights: Sequence[float], k: float = 1.5) -> np.ndarray:
    """PRD B5 — clip values to ``median ± k·MAD`` in log space.

    The values are *shrunk*, not removed: every method keeps its weight.
    """

    array = np.asarray(values, dtype=float)
    if array.size == 0:
        return array
    weight_array = np.asarray(weights, dtype=float)
    if weight_array.size != array.size:
        weight_array = np.ones_like(array)

    x = np.log(np.maximum(array, EPSILON))
    med = weighted_median(x.tolist(), weight_array.tolist())
    mad = weighted_median(np.abs(x - med).tolist(), weight_array.tolist()) * MAD_SCALE
    if mad <= 0:
        return array
    lo, hi = med - k * mad, med + k * mad
    return np.exp(np.clip(x, lo, hi))


def dispersion(values: Sequence[float], weights: Sequence[float], centre: float) -> float:
    """Weighted standard deviation in log space (PRD B8, factor (1))."""

    array = np.asarray(values, dtype=float)
    weight_array = np.asarray(weights, dtype=float)
    if array.size == 0:
        return 0.0
    logs = np.log(np.maximum(array, EPSILON))
    log_centre = math.log(max(centre, EPSILON))
    variance = np.average((logs - log_centre) ** 2, weights=weight_array)
    return float(math.sqrt(variance))


def effective_number_of_methods(weights: Sequence[float]) -> float:
    """Hill number ``N_eff = 1 / Σ w²`` (PRD B8, factor (2))."""

    array = np.asarray(weights, dtype=float)
    if array.size == 0:
        return 0.0
    return float(1.0 / np.sum(array**2))


def interval_overlap_score(
    briefs, weights: Sequence[float], reference: float | None = None
) -> float:  # noqa: ANN001
    """Consensus factor: agreement of the P25–P75 intervals (PRD B8, factor (4)).

    The PRD describes this factor as *"consensus: overlap of P25–P75
    intervals"*. A strict intersection-over-union collapses to zero as soon as
    one method disagrees — which would zero out the whole confidence score for
    exactly the case (a cost floor far below a DCF) the factor exists to
    describe. The measure implemented here is therefore the **weighted share of
    methods whose P25–P75 interval contains the consensus point**, which is the
    overlap read against the consensus rather than against each other. The raw
    intersection-over-union is still reported as a diagnostic.

    ``reference`` is the consensus point (the reconciled weighted median); when
    omitted the weighted median of the interval midpoints is used.
    """

    intervals: list[tuple[float, float, float]] = []
    for brief, weight in zip(briefs, weights, strict=False):
        low = brief.quantiles.get("p25")
        high = brief.quantiles.get("p75")
        if low is None or high is None:
            continue
        intervals.append((float(low), float(high), float(weight)))
    if not intervals:
        return 0.0

    total_weight = sum(weight for _, _, weight in intervals)
    if total_weight <= 0:
        return 0.0

    if reference is None:
        midpoints = [(low + high) / 2 for low, high, _ in intervals]
        reference = weighted_median(midpoints, [w for _, _, w in intervals])

    covering = sum(weight for low, high, weight in intervals if low <= reference <= high)
    return float(covering / total_weight)


def intersection_over_union(briefs) -> float:  # noqa: ANN001
    """Raw P25–P75 intersection-over-union — reported as a diagnostic only."""

    lows: list[float] = []
    highs: list[float] = []
    for brief in briefs:
        low = brief.quantiles.get("p25")
        high = brief.quantiles.get("p75")
        if low is None or high is None:
            continue
        lows.append(float(low))
        highs.append(float(high))
    if not lows:
        return 0.0
    intersection = max(0.0, min(highs) - max(lows))
    union = max(highs) - min(lows)
    if union <= 0:
        return 1.0
    return float(intersection / union)


def winsorisation_report(
    original: Sequence[float], shrunk: Sequence[float], methods: Sequence[str]
) -> list[dict[str, float | str | bool]]:
    """Per-method record of what was shrunk — surfaced in the audit trail."""

    rows: list[dict[str, float | str | bool]] = []
    for method, before, after in zip(methods, original, shrunk, strict=False):
        rows.append(
            {
                "method": method,
                "original": float(before),
                "shrunk": float(after),
                "changed": abs(float(before) - float(after)) > 1e-9,
            }
        )
    return rows
