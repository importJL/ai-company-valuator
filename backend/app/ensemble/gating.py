"""Stage 1 — applicability gating (PRD B2.1, B2.2).

Hard gates *exclude* a method and always carry a reason (PRD B12 principle 1:
*"No silent exclusions — every method either contributes or is reported with a
reason."*). The applicability score ``a_m`` scales the reliability of the
surviving methods.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.engines.inputs import Assumptions, InputBundle
from app.schemas.brief import ValuationBrief
from app.schemas.run import LifecycleStage

#: PRD B2.2 — lifecycle prior per method family.
LIFECYCLE_PRIOR: dict[str, dict[str, float]] = {
    "pre_revenue": {"hybrid": 0.9, "digital": 0.8, "income": 0.1, "market": 0.3, "cost": 0.4},
    "early_growth": {"hybrid": 0.8, "income": 0.5, "market": 0.6, "cost": 0.3, "digital": 0.6},
    "growth": {"income": 0.9, "market": 0.9, "hybrid": 0.5, "cost": 0.2},
    "mature": {"income": 0.9, "market": 0.9, "cost": 0.4, "hybrid": 0.3},
    "declining": {"income": 0.7, "market": 0.6, "cost": 0.7, "hybrid": 0.3},
    "distressed": {"cost": 0.9, "income": 0.4, "market": 0.3, "hybrid": 0.2},
}

#: Families that benefit from asset-heavy businesses (cost/inventory methods).
ASSET_INTENSIVE_FAMILIES = {"cost"}

#: Sector adjustment per family (multiplicative nudges around the prior).
SECTOR_ADJUSTMENT: dict[str, dict[str, float]] = {
    "Financial": {"income": 0.9, "market": 1.0, "cost": 0.6, "hybrid": 0.8},
    "Technology": {"income": 0.9, "market": 1.1, "cost": 0.8, "hybrid": 1.0},
    "Utility": {"income": 1.0, "market": 0.9, "cost": 0.9, "hybrid": 0.8},
    "Real Estate": {"income": 1.0, "market": 0.9, "cost": 1.1, "hybrid": 0.7},
    "Healthcare": {"income": 1.0, "market": 1.0, "cost": 0.9, "hybrid": 0.9},
    "Manufacturing": {"income": 1.0, "market": 1.0, "cost": 1.0, "hybrid": 0.9},
}

DEFAULT_SECTOR_ADJUSTMENT = 1.0


@dataclass(slots=True)
class GateResult:
    """Outcome of the gating stage for one brief."""

    applicable: bool
    reason: str | None = None
    applicability: float = 0.0


def lifecycle_stage_of(bundle: InputBundle) -> LifecycleStage:
    """Derive the lifecycle stage from the bundle (company metadata wins)."""

    declared = bundle.company.get("lifecycle_stage")
    if declared:
        try:
            return LifecycleStage(declared)
        except ValueError:
            pass
    revenue = bundle.fact("revenue", 0.0) or 0.0
    net_income = bundle.fact("net_income")
    if revenue <= 0:
        return LifecycleStage.PRE_REVENUE
    if net_income is None:
        return LifecycleStage.EARLY_GROWTH
    if net_income < 0:
        return LifecycleStage.DECLINING
    equity = bundle.fact("equity", 0.0) or 0.0
    if equity < 0:
        return LifecycleStage.DISTRESSED
    return LifecycleStage.MATURE


def sector_adjustment(method: str, sector: str | None, family: str) -> float:
    """PRD B2.2 — sector nudge per method family."""

    table = SECTOR_ADJUSTMENT.get(sector or "", {})
    return float(table.get(family, DEFAULT_SECTOR_ADJUSTMENT))


def asset_intensity_adjustment(method: str, company: dict) -> float:
    """PRD B2.2 — asset-intensity nudge from the company's balance sheet."""

    family = company.get("_family", "")
    if family not in ASSET_INTENSIVE_FAMILIES:
        return 1.0
    assets = company.get("total_assets")
    revenue = company.get("revenue")
    if not assets or not revenue:
        return 1.0
    intensity = assets / revenue if revenue else 0.0
    if intensity > 3.0:
        return 1.15
    if intensity < 0.5:
        return 0.85
    return 1.0


def applicability(brief: ValuationBrief, bundle: InputBundle) -> float:
    """PRD B2.2 — ``a_m = prior × sector_adjustment × asset_intensity_adjustment``."""

    stage = lifecycle_stage_of(bundle)
    prior = LIFECYCLE_PRIOR.get(stage.value, {}).get(brief.family, 0.5)
    sector = sector_adjustment(brief.method, bundle.company.get("sector"), brief.family)
    intensity = asset_intensity_adjustment(brief.method, bundle.company)
    return max(0.0, min(1.0, prior * sector * intensity))


def hard_gate_reason(
    brief: ValuationBrief, bundle: InputBundle, assumptions: Assumptions
) -> str | None:
    """PRD B2.1 — structural hard gates applied to the *normalised* brief.

    These are the cross-method gates described in the PRD (negative earnings,
    ``g ≥ WACC``, pre-revenue, financial firms, distress). Engine-specific gates
    run earlier, inside the engine itself.
    """

    stage = lifecycle_stage_of(bundle)

    if stage is LifecycleStage.PRE_REVENUE and not bundle.forecast:
        if brief.family in {"income", "market"}:
            return (
                "hard gate: pre-revenue with no forecast — "
                "DCF, RIM and multiples are not applicable"
            )

    sector = bundle.company.get("sector")
    if (
        sector == "Financial"
        and brief.family == "income"
        and brief.method
        in {
            "dcf_enterprise",
            "dcf_equity",
            "aeg",
            "apv",
        }
    ):
        return "hard gate: financial firm — capital is inventory, FCFF/WACC DCF is not applicable"

    if stage is LifecycleStage.DISTRESSED and brief.family in {"income", "market"}:
        return "hard gate: distressed company — going-concern methods are down-weighted"

    earnings = bundle.fact("net_income")
    if (
        earnings is not None
        and earnings < 0
        and brief.method
        in {
            "capitalised_earnings",
            "ddm",
        }
    ):
        return "hard gate: negative or non-normalised earnings"

    if brief.diagnostics.get("g_implied") is not None:
        g_implied = float(brief.diagnostics["g_implied"])
        wacc = brief.diagnostics.get("wacc")
        if wacc and g_implied >= float(wacc):
            return "hard gate: terminal growth is not below the discount rate"

    return None


def apply_gates(
    briefs: list[ValuationBrief], bundle: InputBundle, assumptions: Assumptions
) -> tuple[list[ValuationBrief], list[dict[str, str]]]:
    """Return the surviving briefs plus the list of excluded methods with reasons."""

    surviving: list[ValuationBrief] = []
    excluded: list[dict[str, str]] = []

    for brief in briefs:
        if not brief.applicable:
            excluded.append(
                {
                    "method": brief.method,
                    "reason": brief.exclusion_reason or "excluded by the engine gate",
                }
            )
            continue
        reason = hard_gate_reason(brief, bundle, assumptions)
        if reason:
            excluded.append({"method": brief.method, "reason": reason})
            continue
        score = applicability(brief, bundle)
        surviving.append(brief.model_copy(update={"applicability": score}))

    return surviving, excluded
