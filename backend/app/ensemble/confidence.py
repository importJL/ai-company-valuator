"""Stage 7 — confidence and disagreement diagnostics (PRD B8)."""

from __future__ import annotations

import math

from app.ensemble.outliers import (
    dispersion,
    effective_number_of_methods,
    intersection_over_union,
    interval_overlap_score,
)

CONFIDENCE_BANDS: tuple[tuple[float, str], ...] = (
    (0.75, "High"),
    (0.55, "Moderate"),
    (0.35, "Low"),
    (0.0, "Indicative only"),
)


def band_for(score: float) -> str:
    """PRD B8 — ≥0.75 High · 0.55–0.74 Moderate · 0.35–0.54 Low · <0.35 Indicative."""

    for threshold, label in CONFIDENCE_BANDS:
        if score >= threshold:
            return label
    return "Indicative only"


def confidence(
    points: list[float],
    weights: list[float],
    p50: float,
    data_quality_values: list[float],
    briefs,  # noqa: ANN001 - list of briefs for the overlap factor
    reference: float | None = None,
) -> tuple[float, dict[str, float]]:
    """PRD B8 — the four-factor confidence score.

    ``score = clip(1 − D/ln 3)^0.4 · clip(N_eff/4)^0.2 · C_data^0.2 · C_cons^0.2``

    ``reference`` is the consensus point the P25–P75 intervals are tested
    against; it defaults to ``p50``.
    """

    if not points:
        return 0.0, {"D": 0.0, "N_eff": 0.0, "C_data": 0.0, "C_cons": 0.0}

    d_value = dispersion(points, weights, p50)
    n_eff = effective_number_of_methods(weights)
    weight_total = sum(weights) or 1.0
    c_data = (
        sum(q * w for q, w in zip(data_quality_values, weights, strict=False)) / weight_total
        if data_quality_values
        else 0.0
    )
    c_cons = interval_overlap_score(
        briefs, weights, reference=reference if reference is not None else p50
    )

    factor_d = max(0.0, min(1.0, 1 - d_value / math.log(3)))
    factor_neff = max(0.0, min(1.0, n_eff / 4))
    factor_data = max(0.0, min(1.0, c_data))
    factor_cons = max(0.0, min(1.0, c_cons))

    score = factor_d**0.4 * factor_neff**0.2 * factor_data**0.2 * factor_cons**0.2
    score = round(score, 3)
    return score, {
        "D": d_value,
        "N_eff": n_eff,
        "C_data": c_data,
        "C_cons": c_cons,
        "C_iou": intersection_over_union(briefs),
        "factor_dispersion": factor_d,
        "factor_effective_methods": factor_neff,
        "factor_data": factor_data,
        "factor_consensus": factor_cons,
    }
