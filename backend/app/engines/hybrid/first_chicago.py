"""Hybrid-family engines: First Chicago and VC method (PRD A3)."""

from __future__ import annotations

from app.engines.base import Engine
from app.engines.inputs import Assumptions, EngineError, InputBundle
from app.schemas.brief import DerivationStep, EngineResult, ValuationBrief


class FirstChicagoEngine(Engine):
    """First Chicago method — probability-weighted scenarios (PRD A3, FR-4.3).

    ``V = Σ p_i × V_i`` over the bull / base / bear scenarios supplied by the
    Scenario Studio. The engine is deterministic: scenario probabilities come
    from the bundle, not from an RNG.
    """

    method = "first_chicago"
    family = "hybrid"
    label = "First Chicago"
    value_basis = "enterprise"
    required_categories = ("financial_facts", "market_data")

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        scenarios = bundle.forecast.get("scenarios") or []
        if not scenarios:
            return "hard gate: no scenarios defined (Scenario Studio empty)"
        if bundle.fact("revenue", 0.0) in (None, 0.0) and not bundle.forecast.get("fcff"):
            return "hard gate: pre-revenue with no forecast"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        scenarios = bundle.forecast.get("scenarios") or []
        probability_sum = sum(float(s.get("probability", 0.0)) for s in scenarios)
        if probability_sum <= 0:
            raise EngineError(
                code="INVALID_ASSUMPTION",
                message="scenario probabilities must sum to more than zero",
                field="scenarios",
            )
        if abs(probability_sum - 1.0) > 0.01:
            raise EngineError(
                code="INVALID_ASSUMPTION",
                message=f"scenario probabilities must sum to 1.0, got {probability_sum:.4f}",
                field="scenarios",
            )

        contributions: list[float] = []
        for scenario in scenarios:
            value = float(scenario.get("value", 0.0))
            probability = float(scenario.get("probability", 0.0))
            contributions.append(value * probability)

        point = sum(contributions)
        values = [float(s.get("value", 0.0)) for s in scenarios]
        quantiles = {
            "p10": min(values),
            "p25": min(values) + (point - min(values)) * 0.5,
            "p50": point,
            "p75": point + (max(values) - point) * 0.5,
            "p90": max(values),
        }

        derivation = [
            DerivationStep(
                label=f"{s.get('name', 'scenario')} ({float(s.get('probability', 0)):.0%})",
                formula="contribution = p × V",
                substituted=(
                    f"{float(s.get('probability', 0)):.2f} × {float(s.get('value', 0)):,.0f}"
                ),
                result=float(s.get("value", 0.0)) * float(s.get("probability", 0.0)),
            )
            for s in scenarios
        ]
        derivation.append(
            DerivationStep(
                label="First Chicago value",
                formula="V = Σ p_i × V_i",
                substituted=" + ".join(f"{c:,.0f}" for c in contributions),
                result=point,
            )
        )

        brief = ValuationBrief(
            method=self.method,
            family="hybrid",
            value_basis="enterprise",
            point=point,
            quantiles=quantiles,
            currency=assumptions.currency,
            applicable=True,
            diagnostics={
                "scenario_count": len(scenarios),
                "probability_sum": probability_sum,
            },
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(brief=brief, derivation=derivation)


class VCMethodEngine(Engine):
    """VC method — value from the next-round pre-money plus dilution (PRD A3)."""

    method = "vc_method"
    family = "hybrid"
    label = "VC Method"
    value_basis = "equity"
    required_categories = ("financial_facts",)

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if not bundle.forecast.get("next_round_pre_money"):
            return "hard gate: no next-round pre-money valuation (Scenario Studio empty)"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        pre_money = float(bundle.forecast["next_round_pre_money"])
        investment = float(bundle.forecast.get("next_round_investment", 0.0))
        dilution = float(bundle.forecast.get("next_round_dilution", 0.0))
        if dilution <= 0 or dilution >= 1:
            raise EngineError(
                code="INVALID_ASSUMPTION",
                message="next-round dilution must be strictly between 0 and 1",
                field="next_round_dilution",
            )
        post_money = pre_money + investment
        value = post_money * (1 - dilution)

        brief = ValuationBrief(
            method=self.method,
            family="hybrid",
            value_basis="equity",
            point=value,
            quantiles={
                "p10": value * 0.75,
                "p25": value * 0.88,
                "p50": value,
                "p75": value * 1.12,
                "p90": value * 1.25,
            },
            currency=assumptions.currency,
            applicable=True,
            diagnostics={
                "pre_money": pre_money,
                "post_money": post_money,
                "dilution": dilution,
            },
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(
            brief=brief,
            derivation=[
                DerivationStep(
                    label="VC value",
                    formula="V = (Pre-money + Investment) × (1 − dilution)",
                    substituted=f"({pre_money:,.0f} + {investment:,.0f}) × (1 − {dilution:.1%})",
                    result=value,
                )
            ],
        )
