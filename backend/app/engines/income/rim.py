"""Residual Income Model / EVA (PRD A3, income family)."""

from __future__ import annotations

from app.engines.base import Engine
from app.engines.inputs import (
    Assumptions,
    EngineError,
    InputBundle,
    validate_clean_surplus,
)
from app.schemas.brief import DerivationStep, EngineResult, ValuationBrief


class RIMEngine(Engine):
    """Residual income: ``V₀ = B₀ + Σ (RI_t/(1+r_e)^t) + terminal residual income``."""

    method = "rim"
    family = "income"
    label = "RIM / EVA"
    value_basis = "equity"
    required_categories = ("financial_facts", "market_data")

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if bundle.fact("equity") is None:
            return "hard gate: book equity is required for the residual income model"
        if bundle.fact("net_income") is None:
            return "hard gate: net income is required for the residual income model"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        cost_of_equity = assumptions.cost_of_equity
        if cost_of_equity is None:
            if assumptions.risk_free_rate is None or assumptions.erp is None:
                raise EngineError(
                    code="MISSING_INPUT",
                    message="cost of equity requires risk_free_rate and erp",
                    field="cost_of_equity",
                )
            beta = assumptions.beta if assumptions.beta is not None else 1.0
            cost_of_equity = assumptions.risk_free_rate + beta * assumptions.erp

        book_equity = bundle.require("equity")
        net_income = bundle.require("net_income")
        if book_equity <= 0:
            raise EngineError(
                code="NON_POSITIVE_DENOMINATOR",
                message="book equity must be positive for the residual income model",
                field="equity",
            )

        dividends = bundle.fact("dividends_paid", 0.0) or 0.0
        # Opening book value implied by the reported figures; the clean-surplus
        # identity then has to reconcile with the reported closing equity.
        opening_equity = book_equity - net_income + dividends
        validate_clean_surplus(
            bundle,
            opening_equity=opening_equity,
            net_income=net_income,
            dividends=dividends,
            closing_equity=book_equity,
        )

        years = assumptions.forecast_years
        growth = bundle.forecast.get("fcff_growth", 0.03)
        payout = (dividends / net_income) if net_income else 0.0

        residual_income: list[float] = []
        book_values: list[float] = []
        current_book = book_equity
        for t in range(1, years + 1):
            income = net_income * ((1 + growth) ** t)
            charge = cost_of_equity * current_book
            residual_income.append(income - charge)
            current_book = current_book + income * (1 - payout)
            book_values.append(current_book)

        pv_residual = sum(
            ri / ((1 + cost_of_equity) ** t) for t, ri in enumerate(residual_income, start=1)
        )
        terminal_ri = (
            residual_income[-1]
            * (1 + assumptions.terminal_g)
            / (cost_of_equity - assumptions.terminal_g)
        )
        pv_terminal = terminal_ri / ((1 + cost_of_equity) ** years)
        equity_value = book_equity + pv_residual + pv_terminal

        derivation = [
            DerivationStep(
                label="Opening book value",
                formula="B₀",
                substituted=f"{book_equity:,.0f}",
                result=book_equity,
            ),
            DerivationStep(
                label="Residual income",
                formula="RI_t = NI_t − r_e × B_{t−1}",
                substituted=", ".join(
                    f"{net_income * ((1 + growth) ** t):,.0f}−{cost_of_equity:.3f}×"
                    f"{(book_equity if t == 1 else book_values[t - 2]):,.0f}"
                    for t in range(1, years + 1)
                ),
                result=pv_residual,
            ),
            DerivationStep(
                label="Equity value",
                formula="V₀ = B₀ + Σ PV(RI_t) + PV(RI_terminal)",
                substituted=f"{book_equity:,.0f} + {pv_residual:,.0f} + {pv_terminal:,.0f}",
                result=equity_value,
            ),
        ]

        spread = bundle.forecast.get("fcff_range") or 0.20
        brief = ValuationBrief(
            method=self.method,
            family="income",
            value_basis="equity",
            point=equity_value,
            quantiles={
                "p10": equity_value * (1 - spread),
                "p25": equity_value * (1 - spread / 2),
                "p50": equity_value,
                "p75": equity_value * (1 + spread / 2),
                "p90": equity_value * (1 + spread),
            },
            currency=assumptions.currency,
            applicable=True,
            diagnostics={
                "cost_of_equity": cost_of_equity,
                "opening_book_value": book_equity,
                "pv_residual_income": pv_residual,
                "pv_terminal_residual_income": pv_terminal,
            },
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(brief=brief, derivation=derivation)
