"""Stage 2 — data-quality score ``q_m`` (PRD B3).

``q_m = (f_filing · f_forecast · f_market · f_staleness · f_prov) ** (1/5)``
"""

from __future__ import annotations

import math

from app.schemas.brief import ValuationBrief

FORECAST_SOURCE_SCORE: dict[str, float] = {
    "management": 1.0,
    "analyst_consensus": 0.85,
    "extrapolated": 0.55,
    "none": 0.2,
}


def data_quality(brief: ValuationBrief, run) -> float:  # noqa: ANN001 - run context duck-typed
    """Geometric mean of the five quality factors (PRD B3)."""

    if run.has_audited_filings:
        f_filing = 1.0
    elif run.has_unaudited:
        f_filing = 0.7
    else:
        f_filing = 0.4

    f_forecast = FORECAST_SOURCE_SCORE.get(run.forecast_source, 0.2)

    peer_count = getattr(run, "peer_count", 0)
    if peer_count < 3:
        f_market = 0.15
    elif peer_count < 6:
        f_market = 0.6
    else:
        f_market = 1.0

    f_staleness = max(0.0, 1.0 - run.days_since_data / 365)

    provenance = brief.provenance_detail
    f_prov = (
        1.0 if provenance and all(p.confidence.value != "UNVERIFIED" for p in provenance) else 0.6
    )

    product = f_filing * f_forecast * f_market * f_staleness * f_prov
    if product <= 0:
        return 0.0
    return product ** (1 / 5)


def provenance_factor(brief: ValuationBrief) -> float:
    """Standalone provenance factor (used by the narrative and the audit view)."""

    if not brief.provenance_detail:
        return 0.6
    return 1.0 if all(p.confidence.value != "UNVERIFIED" for p in brief.provenance_detail) else 0.6


def staleness_factor(days_since_data: int) -> float:
    return max(0.0, 1.0 - days_since_data / 365)


def log_score(value: float, exponent: float) -> float:
    """``ln(value ** exponent)`` guarded against zero (PRD B4.1)."""

    if value <= 0:
        return -math.inf
    return exponent * math.log(value)
