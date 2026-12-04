"""Cost/asset-family engines: book value, adjusted NAV and replacement cost (PRD A3)."""

from __future__ import annotations

from app.engines.base import Engine
from app.engines.inputs import Assumptions, InputBundle
from app.schemas.brief import DerivationStep, EngineResult, ValuationBrief


class BookValueEngine(Engine):
    """Book value of equity (PRD A3, cost family)."""

    method = "book_value"
    family = "cost"
    label = "Book Value"
    value_basis = "equity"
    required_categories = ("financial_facts",)

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if bundle.fact("equity") is None:
            return "hard gate: book equity is unavailable"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        equity = bundle.require("equity")
        brief = ValuationBrief(
            method=self.method,
            family="cost",
            value_basis="equity",
            point=equity,
            quantiles={
                "p10": equity * 0.9,
                "p25": equity * 0.95,
                "p50": equity,
                "p75": equity * 1.05,
                "p90": equity * 1.1,
            },
            currency=assumptions.currency,
            applicable=True,
            diagnostics={"book_equity": equity},
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(
            brief=brief,
            derivation=[
                DerivationStep(
                    label="Book value",
                    formula="V = Total equity",
                    substituted=f"{equity:,.0f}",
                    result=equity,
                )
            ],
        )


class AdjustedNAVEngine(Engine):
    """Adjusted net asset value: assets marked to a premium/discount to book (PRD A3)."""

    method = "adjusted_nav"
    family = "cost"
    label = "Adjusted NAV"
    value_basis = "equity"
    required_categories = ("financial_facts",)

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if bundle.fact("total_assets") is None or bundle.fact("total_liabilities") is None:
            return "hard gate: total assets and liabilities are unavailable"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        assets = bundle.require("total_assets")
        liabilities = bundle.require("total_liabilities")
        adjustments = bundle.forecast.get("nav_adjustments") or {}
        goodwill = bundle.fact("goodwill", 0.0) or 0.0
        intangibles = bundle.fact("intangibles", 0.0) or 0.0

        adjustment = float(adjustments.get("pct", 0.0))
        haircut = float(adjustments.get("intangible_haircut", 0.5))
        adjusted_assets = assets - goodwill - intangibles * haircut + assets * adjustment
        equity = adjusted_assets - liabilities

        brief = ValuationBrief(
            method=self.method,
            family="cost",
            value_basis="equity",
            point=equity,
            quantiles={
                "p10": equity * 0.9,
                "p25": equity * 0.95,
                "p50": equity,
                "p75": equity * 1.05,
                "p90": equity * 1.1,
            },
            currency=assumptions.currency,
            applicable=True,
            diagnostics={
                "total_assets": assets,
                "total_liabilities": liabilities,
                "goodwill_removed": goodwill,
                "intangible_haircut": haircut,
                "premium_pct": adjustment,
            },
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(
            brief=brief,
            derivation=[
                DerivationStep(
                    label="Adjusted NAV",
                    formula="NAV = (Assets − Goodwill − Haircut×Intangibles) − Liabilities",
                    substituted=f"({assets:,.0f} − {goodwill:,.0f} − {haircut:.0%}×"
                    f"{intangibles:,.0f}) − {liabilities:,.0f}",
                    result=equity,
                )
            ],
        )


class ReplacementCostEngine(Engine):
    """Replacement cost: tangible assets revalued at replacement multiples (PRD A3)."""

    method = "replacement_cost"
    family = "cost"
    label = "Replacement Cost"
    value_basis = "equity"
    required_categories = ("financial_facts",)

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if bundle.fact("total_assets") is None:
            return "hard gate: total assets are unavailable"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        assets = bundle.require("total_assets")
        liabilities = bundle.fact("total_liabilities", 0.0) or 0.0
        goodwill = bundle.fact("goodwill", 0.0) or 0.0
        intangibles = bundle.fact("intangibles", 0.0) or 0.0
        replacement_multiple = float(bundle.forecast.get("replacement_multiple", 1.0))

        tangible_assets = max(assets - goodwill - intangibles, 0.0)
        replaced = tangible_assets * replacement_multiple
        equity = replaced - liabilities

        brief = ValuationBrief(
            method=self.method,
            family="cost",
            value_basis="equity",
            point=equity,
            quantiles={
                "p10": equity * 0.85,
                "p25": equity * 0.93,
                "p50": equity,
                "p75": equity * 1.07,
                "p90": equity * 1.15,
            },
            currency=assumptions.currency,
            applicable=True,
            diagnostics={
                "tangible_assets": tangible_assets,
                "replacement_multiple": replacement_multiple,
            },
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(
            brief=brief,
            derivation=[
                DerivationStep(
                    label="Replacement cost",
                    formula="RC = Tangible assets × replacement multiple − liabilities",
                    substituted=(
                        f"{tangible_assets:,.0f}×{replacement_multiple:.2f} − {liabilities:,.0f}"
                    ),
                    result=equity,
                )
            ],
        )
