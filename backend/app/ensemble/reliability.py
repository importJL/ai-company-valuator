"""Stage 3 — reliability prior and diagnostics penalties (PRD B4).

``s_m = α·ln(a_m) + β·ln(q_m) + γ·ln(h_m) − Σ_k π_k``

with ``α = 1.0``, ``β = 0.8``, ``γ = 0.6`` and ``h_m`` the historical
out-of-sample accuracy of the method (0.7 when unknown).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.schemas.brief import ValuationBrief

ALPHA = 1.0
BETA = 0.8
GAMMA = 0.6
DEFAULT_HISTORICAL_ACCURACY = 0.7

#: PRD B4.2 penalty table.
PENALTY_TV_SHARE = 0.35
PENALTY_EXIT_MULTIPLE = 0.25
PENALTY_IMPLIED_G = 0.30
PENALTY_DISPERSION = 0.20
PENALTY_ASSUMPTION_DEVIATION = 0.15
PENALTY_MANUAL_OVERRIDE = 0.20

TV_SHARE_THRESHOLD = 0.80
EXIT_MULTIPLE_BAND = (0.5, 2.0)
GDP_MULTIPLE = 1.5
DISPERSION_THRESHOLD = 10.0
ASSUMPTION_SIGMA_THRESHOLD = 2.0
MANUAL_OVERRIDE_THRESHOLD = 2


@dataclass(slots=True)
class Reliability:
    """Reliability score and its decomposition."""

    method: str
    score: float
    applicability: float
    quality: float
    historical_accuracy: float
    penalties: dict[str, float] = field(default_factory=dict)

    @property
    def total_penalty(self) -> float:
        return sum(self.penalties.values())


def diagnostics_penalties(
    brief: ValuationBrief,
    *,
    peer_median_exit_multiple: float | None = None,
    nominal_gdp_growth: float | None = None,
    assumption_sigma_deviation: float | None = None,
    manual_override_count: int = 0,
) -> dict[str, float]:
    """Compute the diagnostic penalties π_k of PRD B4.2."""

    penalties: dict[str, float] = {}
    diagnostics = brief.diagnostics or {}

    tv_share = diagnostics.get("tv_share")
    if tv_share is not None and float(tv_share) > TV_SHARE_THRESHOLD:
        penalties["tv_share"] = PENALTY_TV_SHARE

    implied_multiple = diagnostics.get("implied_exit_multiple")
    if implied_multiple is not None and peer_median_exit_multiple:
        low = peer_median_exit_multiple * EXIT_MULTIPLE_BAND[0]
        high = peer_median_exit_multiple * EXIT_MULTIPLE_BAND[1]
        if not (low <= float(implied_multiple) <= high):
            penalties["exit_multiple"] = PENALTY_EXIT_MULTIPLE

    implied_g = diagnostics.get("implied_g")
    if implied_g is not None and nominal_gdp_growth:
        if float(implied_g) > GDP_MULTIPLE * float(nominal_gdp_growth):
            penalties["implied_g"] = PENALTY_IMPLIED_G

    p10 = brief.quantiles.get("p10")
    p90 = brief.quantiles.get("p90")
    if p10 and p90 and float(p10) > 0 and float(p90) / float(p10) > DISPERSION_THRESHOLD:
        penalties["dispersion"] = PENALTY_DISPERSION

    if assumption_sigma_deviation is not None and abs(assumption_sigma_deviation) > (
        ASSUMPTION_SIGMA_THRESHOLD
    ):
        penalties["assumption_deviation"] = PENALTY_ASSUMPTION_DEVIATION

    if manual_override_count > MANUAL_OVERRIDE_THRESHOLD:
        penalties["manual_overrides"] = PENALTY_MANUAL_OVERRIDE

    return penalties


def reliability(
    brief: ValuationBrief,
    *,
    quality: float,
    historical_accuracy: float = DEFAULT_HISTORICAL_ACCURACY,
    penalties: dict[str, float] | None = None,
    alpha: float = ALPHA,
    beta: float = BETA,
    gamma: float = GAMMA,
) -> Reliability:
    """PRD B4.1 — the log-linear reliability score."""

    applicability_value = max(brief.applicability, 1e-9)
    quality_value = max(quality, 1e-9)
    accuracy = max(historical_accuracy, 1e-9)

    score = (
        alpha * math.log(applicability_value)
        + beta * math.log(quality_value)
        + gamma * math.log(accuracy)
        - sum((penalties or {}).values())
    )
    return Reliability(
        method=brief.method,
        score=score,
        applicability=brief.applicability,
        quality=quality,
        historical_accuracy=historical_accuracy,
        penalties=penalties or {},
    )


def softmax_weights(scores: dict[str, float], temperature: float = 1.5) -> dict[str, float]:
    """PRD B4.3 — ``w_m = exp(γ_w·s_m) / Σ exp(γ_w·s_j)``.

    A higher temperature concentrates weight on the most reliable method; a
    lower one produces a broad consensus.
    """

    if not scores:
        return {}
    raw = {method: math.exp(temperature * score) for method, score in scores.items()}
    total = sum(raw.values())
    if total <= 0:
        # Degenerate case: fall back to an equal split.
        share = 1.0 / len(scores)
        return {method: share for method in scores}
    return {method: value / total for method, value in raw.items()}


def renormalise(weights: dict[str, float]) -> dict[str, float]:
    total = sum(weights.values())
    if total <= 0:
        return {method: 1.0 / len(weights) for method in weights} if weights else {}
    return {method: value / total for method, value in weights.items()}
