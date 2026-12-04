"""The ensemble reconciler — PRD Part B, end to end.

This module is the direct transcription of the Part B §B10 pseudocode:

    hydrate → bridge → engine gates → to_equity → live set
      → data quality → applicability → reliability → softmax weights
      → engine selection → reconcile → confidence → narrative

Every stage is separately importable so it can be unit-tested in isolation
(PRD A1: *"each independently testable"*).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.engines.bridge import EquityBridge, to_equity
from app.engines.inputs import Assumptions, InputBundle
from app.ensemble.confidence import band_for, confidence
from app.ensemble.gating import apply_gates
from app.ensemble.narrative import build_narrative
from app.ensemble.outliers import winsorisation_report, winsorize_log
from app.ensemble.pooling import (
    aggregates,
    bma_mixture_quantiles,
    bma_weights,
    choose_engine,
    geometric_pool,
    linear_pool,
)
from app.ensemble.quality import data_quality
from app.ensemble.reliability import diagnostics_penalties, reliability, softmax_weights
from app.schemas.brief import EquityBrief, ValuationBrief
from app.schemas.run import EnsembleResult, RunStatus

#: Default weight temperature (PRD B4.3).
GAMMA_W = 1.5


@dataclass(slots=True)
class RunContext:
    """Facts about the run that the quality score needs (PRD B3)."""

    has_audited_filings: bool = False
    has_unaudited: bool = False
    forecast_source: str = "none"
    peer_count: int = 0
    days_since_data: int = 0
    n_labeled: int = 0
    meta_learner_available: bool = False
    nominal_gdp_growth: float | None = None
    peer_median_exit_multiple: float | None = None
    sector_default_assumption_sigma: float | None = None
    cv_score_ok: bool = True


@dataclass(slots=True)
class HolisticResult:
    """The consolidated outcome (PRD B10)."""

    status: RunStatus
    point: float = 0.0
    p10: float = 0.0
    p50: float = 0.0
    p90: float = 0.0
    per_share: dict[str, float] = field(default_factory=dict)
    method_weights: dict[str, float] = field(default_factory=dict)
    excluded: list[dict[str, str]] = field(default_factory=list)
    confidence: float = 0.0
    confidence_band: str = "Indicative only"
    disagreement: float = 0.0
    engine: str = "linear_pool"
    narrative: str = ""
    briefs: list[ValuationBrief] = field(default_factory=list)
    equity_briefs: list[EquityBrief] = field(default_factory=list)
    provenance: list[str] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_result(self, currency: str = "USD") -> EnsembleResult:
        return EnsembleResult(
            algorithm=self.engine,
            point=self.point,
            p10=self.p10,
            p25=self.diagnostics.get("p25"),
            p50=self.p50,
            p75=self.diagnostics.get("p75"),
            p90=self.p90,
            currency=currency,
            weighted_mean=self.diagnostics.get("weighted_mean"),
            weighted_median=self.diagnostics.get("weighted_median"),
            geometric_mean=self.diagnostics.get("geometric_mean"),
            harmonic_mean=self.diagnostics.get("harmonic_mean"),
            effective_methods=self.diagnostics.get("effective_methods", 0.0),
            disagreement=self.disagreement,
            confidence=self.confidence,
            confidence_band=self.confidence_band,
            narrative=self.narrative,
            method_weights=self.method_weights,
            excluded=self.excluded,
            per_share=self.per_share,
            diagnostics=self.diagnostics,
            briefs=self.briefs,
            status=self.status,
        )


def holistic_valuation(
    *,
    bundle: InputBundle,
    assumptions: Assumptions,
    briefs: list[ValuationBrief],
    bridge: EquityBridge,
    context: RunContext | None = None,
    algorithm: str = "auto",
) -> HolisticResult:
    """Run the full Part B pipeline over the engine briefs."""

    context = context or RunContext()

    # --- Stage 1: applicability gating --------------------------------
    live_briefs, excluded = apply_gates(briefs, bundle, assumptions)
    excluded_briefs = [b for b in briefs if not b.applicable]

    # --- Normalisation: everything becomes equity value ----------------
    equity_briefs = [to_equity(brief, bridge) for brief in briefs]
    equity_by_method = {eb.brief.method: eb for eb in equity_briefs}
    live_equity = [equity_by_method[b.method] for b in live_briefs if b.method in equity_by_method]

    if not live_equity:
        return HolisticResult(
            status=RunStatus.INSUFFICIENT_DATA,
            excluded=excluded,
            briefs=briefs,
            equity_briefs=equity_briefs,
            provenance=bundle.provenance_tokens(),
            narrative=(
                "Insufficient data: every requested method failed a hard gate. "
                "See the excluded list for the reasons."
            ),
        )

    # --- Stages 2 & 3: quality, applicability, reliability --------------
    run_view = _RunView(bundle, context)
    live_briefs = [
        brief.model_copy(
            update={
                "data_quality": data_quality(brief, run_view),
                "applicability": brief.applicability or _default_applicability(brief, bundle),
            }
        )
        for brief in live_briefs
    ]

    scores: dict[str, float] = {}
    enriched: list[ValuationBrief] = []
    for brief in live_briefs:
        penalties = diagnostics_penalties(
            brief,
            peer_median_exit_multiple=context.peer_median_exit_multiple,
            nominal_gdp_growth=context.nominal_gdp_growth,
            assumption_sigma_deviation=context.sector_default_assumption_sigma,
            manual_override_count=len(bundle.manual_overrides),
        )
        rel = reliability(brief, quality=brief.data_quality, penalties=penalties)
        scores[brief.method] = rel.score
        enriched.append(
            brief.model_copy(
                update={
                    "diagnostics": {
                        **(brief.diagnostics or {}),
                        "reliability_score": rel.score,
                        "reliability_penalties": penalties,
                    }
                }
            )
        )
    live_briefs = enriched

    weights = softmax_weights(scores, temperature=GAMMA_W)

    # --- Stage 5: engine selection -------------------------------------
    points = [equity_by_method[b.method].point for b in live_briefs]
    weight_list = [weights.get(b.method, 0.0) for b in live_briefs]
    dispersion_value = _dispersion(points, weight_list)
    mix = [b.family for b in live_briefs]
    selected = (
        choose_engine(
            n_labeled=context.n_labeled,
            dispersion=dispersion_value,
            method_mix=mix,
            cv_score_ok=context.cv_score_ok,
        )
        if algorithm == "auto"
        else algorithm
    )
    fallback_note: str | None = None
    if selected == "stacking" and not context.meta_learner_available:
        # PRD B12 principle 5 — calibration over elegance. Without a trained and
        # validated meta-learner we fall back to the transparent BMA pooling.
        fallback_note = (
            "stacking was selected but no validated meta-learner is available; "
            "fell back to BMA pooling"
        )
        selected = "bma"

    # --- Stage 4: winsorization (shrink, never delete) -----------------
    shrunk = winsorize_log(points, weight_list)
    quantiles = [equity_by_method[b.method].quantiles for b in live_briefs]

    pooled = _pool(
        selected,
        shrunk.tolist(),
        quantiles,
        weight_list,
        scores,
        [b.method for b in live_briefs],
    )
    point = pooled.point

    # --- Stage 6: reconciliation ----------------------------------------
    agg = aggregates(shrunk.tolist(), weight_list, all_multiple_based=_all_market(live_briefs))
    point = float(agg["weighted_median"] or point)

    mixture = bma_mixture_quantiles(quantiles, weight_list, targets=(0.10, 0.25, 0.50, 0.75, 0.90))
    p10 = mixture.get("p10", pooled.quantiles.get("p10", point))
    p50 = mixture.get("p50", pooled.quantiles.get("p50", point))
    p90 = mixture.get("p90", pooled.quantiles.get("p90", point))

    # --- Stage 7: confidence & disagreement -----------------------------
    score, factors = confidence(
        points,
        weight_list,
        p50,
        [b.data_quality for b in live_briefs],
        live_equity,
        reference=point,
    )

    # --- Stage 8: narrative ---------------------------------------------
    narrative = build_narrative(
        live_briefs,
        weights,
        point,
        p10,
        p90,
        currency=assumptions.currency,
        excluded=excluded,
        confidence_score=score,
    )

    diagnostics: dict[str, Any] = {
        **agg,
        **factors,
        "p25": mixture.get("p25"),
        "p75": mixture.get("p75"),
        "effective_methods": factors.get("N_eff", 0.0),
        "dispersion": dispersion_value,
        "algorithm": selected,
        "weights_temperature": GAMMA_W,
        "winsorisation": winsorisation_report(
            points, shrunk.tolist(), [b.method for b in live_briefs]
        ),
        "reliability_scores": scores,
        **({"note": fallback_note} if fallback_note else {}),
    }

    per_share: dict[str, float] = {}
    if bridge.diluted_shares:
        per_share = {
            "p10": p10 / bridge.diluted_shares,
            "p50": p50 / bridge.diluted_shares,
            "p90": p90 / bridge.diluted_shares,
        }

    return HolisticResult(
        status=RunStatus.SUCCEEDED,
        point=point,
        p10=p10,
        p50=p50,
        p90=p90,
        per_share=per_share,
        method_weights=weights,
        excluded=excluded,
        confidence=score,
        confidence_band=band_for(score),
        disagreement=dispersion_value,
        engine=selected,
        narrative=narrative,
        briefs=[*excluded_briefs, *live_briefs],
        equity_briefs=equity_briefs,
        provenance=bundle.provenance_tokens(),
        diagnostics=diagnostics,
    )


# --- helpers ----------------------------------------------------------------


class _RunView:
    """Adapter exposing the fields :func:`app.ensemble.quality.data_quality` needs."""

    def __init__(self, bundle: InputBundle, context: RunContext) -> None:
        self.has_audited_filings = bundle.has_audited_filings or context.has_audited_filings
        self.has_unaudited = bundle.has_unaudited or context.has_unaudited
        self.forecast_source = context.forecast_source or bundle.forecast_source
        self.peer_count = context.peer_count or len(bundle.peers)
        self.days_since_data = bundle.days_since_data or context.days_since_data


def _default_applicability(brief: ValuationBrief, bundle: InputBundle) -> float:
    from app.ensemble.gating import applicability

    return applicability(brief, bundle)


def _dispersion(points: list[float], weights: list[float]) -> float:
    from app.ensemble.outliers import dispersion

    if not points:
        return 0.0
    return dispersion(
        points,
        weights,
        sum(p * w for p, w in zip(points, weights, strict=False)) / (sum(weights) or 1),
    )


def _all_market(briefs: list[ValuationBrief]) -> bool:
    return bool(briefs) and all(b.family == "market" for b in briefs)


def _pool(
    algorithm: str,
    points: list[float],
    quantiles: list[dict[str, float]],
    weights: list[float],
    scores: dict[str, float],
    methods: list[str],
):
    if algorithm == "geometric":
        return geometric_pool(points, quantiles, weights)
    if algorithm == "bma":
        posterior = bma_weights(scores)
        aligned = [posterior.get(method, 0.0) for method in methods]
        total = sum(aligned) or 1.0
        aligned = [w / total for w in aligned]
        mixture = bma_mixture_quantiles(quantiles, aligned, targets=(0.10, 0.25, 0.50, 0.75, 0.90))
        point = mixture.get(
            "p50",
            sum(p * w for p, w in zip(points, weights, strict=False)) / (sum(weights) or 1),
        )
        from app.ensemble.pooling import PooledDistribution

        return PooledDistribution("bma", point, mixture, posterior, {"n_methods": len(points)})
    pooled = linear_pool(points, quantiles, weights)
    pooled.algorithm = algorithm
    return pooled
