"""Input bundle, assumptions and the input-validation gate (PRD FR-2.2).

The bundle is the *only* way data reaches an engine. It carries the values and,
for each of them, the provenance record that lets the UI answer "where did this
number come from?" (PRD FR-1.5, FR-4.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.schemas.provenance import Provenance


class EngineError(Exception):
    """Structured failure raised by the validation gate (PRD FR-2.2)."""

    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "field": self.field}


#: Structured error codes referenced by the API layer and the tests.
ERROR_CODES = {
    "FCFF_WACC_MISMATCH",
    "FCFE_COST_OF_EQUITY_MISMATCH",
    "TERMINAL_G_GE_WACC",
    "NON_POSITIVE_DENOMINATOR",
    "CLEAN_SURPLUS_VIOLATION",
    "NEGATIVE_EARNINGS",
    "MISSING_INPUT",
    "INVALID_ASSUMPTION",
    "PRE_REVENUE_NO_FORECAST",
    "FINANCIAL_INSTITUTION",
    "DISTRESSED",
}


@dataclass(slots=True)
class Fact:
    """One provenanced input value."""

    name: str
    value: float
    unit: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    form_type: str | None = None
    source_id: str | None = None
    version_hash: str | None = None

    def token(self) -> str:
        return f"{self.source_id or 'unknown'}@{self.version_hash or 'nohash'}"


@dataclass(slots=True)
class Assumptions:
    """Versioned assumption set (PRD A7 ``assumption_sets``, FR-5.2)."""

    wacc: float | None = None
    cost_of_equity: float | None = None
    risk_free_rate: float | None = None
    erp: float | None = None
    beta: float | None = None
    tax_rate: float = 0.21
    terminal_g: float = 0.025
    seed: int = 42
    currency: str = "USD"
    forecast_years: int = 5
    overrides: dict[str, Any] = field(default_factory=dict)

    def payload(self) -> dict[str, Any]:
        return {
            "wacc": self.wacc,
            "cost_of_equity": self.cost_of_equity,
            "risk_free_rate": self.risk_free_rate,
            "erp": self.erp,
            "beta": self.beta,
            "tax_rate": self.tax_rate,
            "terminal_g": self.terminal_g,
            "seed": self.seed,
            "currency": self.currency,
            "forecast_years": self.forecast_years,
            **({"overrides": self.overrides} if self.overrides else {}),
        }

    def effective_wacc(self) -> float:
        """WACC from CAPM when not supplied explicitly."""

        if self.wacc is not None:
            return self.wacc
        if self.risk_free_rate is None or self.erp is None:
            raise EngineError(
                code="MISSING_INPUT",
                message="wacc not supplied and CAPM inputs (risk_free_rate, erp) are incomplete",
                field="wacc",
            )
        beta = self.beta if self.beta is not None else 1.0
        cost_of_equity = self.cost_of_equity
        if cost_of_equity is None:
            cost_of_equity = self.risk_free_rate + beta * self.erp
        return cost_of_equity * (1 - self.tax_rate)


@dataclass(slots=True)
class InputBundle:
    """Everything an engine may read, with provenance attached."""

    company_id: str
    as_of: date
    facts: dict[str, Fact] = field(default_factory=dict)
    market: dict[str, Fact] = field(default_factory=dict)
    provenance: list[Provenance] = field(default_factory=list)
    company: dict[str, Any] = field(default_factory=dict)
    peers: list[dict[str, Any]] = field(default_factory=list)
    forecast: dict[str, Any] = field(default_factory=dict)
    inputs_hash: str = ""
    days_since_data: int = 0
    forecast_source: str = "none"
    has_audited_filings: bool = False
    has_unaudited: bool = False
    manual_overrides: list[str] = field(default_factory=list)

    # -- accessors -------------------------------------------------------
    def fact(self, name: str, default: float | None = None) -> float | None:
        item = self.facts.get(name)
        return item.value if item is not None else default

    def require(self, name: str) -> float:
        item = self.facts.get(name)
        if item is None:
            raise EngineError(
                code="MISSING_INPUT", message=f"required input '{name}' is missing", field=name
            )
        return item.value

    def market_fact(self, name: str, default: float | None = None) -> float | None:
        item = self.market.get(name)
        return item.value if item is not None else default

    def provenance_tokens(self) -> list[str]:
        return [p.as_payload() for p in self.provenance]

    def value_of(self, name: str) -> float:
        """Alias of :meth:`require` kept for readability at call sites."""

        return self.require(name)


# --- validation gate --------------------------------------------------------


def validate_dcf_consistency(
    bundle: InputBundle, assumptions: Assumptions, *, free_cash_flow_to_firm: bool = True
) -> None:
    """FR-2.2 consistency checks for discount-rate based methods."""

    wacc = assumptions.effective_wacc()
    if not math.isfinite(wacc) or wacc <= 0:
        raise EngineError(
            code="INVALID_ASSUMPTION",
            message=f"discount rate must be positive, got {wacc}",
            field="wacc",
        )
    if assumptions.terminal_g >= wacc:
        raise EngineError(
            code="TERMINAL_G_GE_WACC",
            message=(
                f"terminal growth ({assumptions.terminal_g:.4f}) must be below "
                f"the discount rate ({wacc:.4f})"
            ),
            field="terminal_g",
        )
    # Both rates may be supplied (a derived assumption set carries them), but
    # they must be consistent: WACC is the after-tax cost of equity. A mismatch
    # means the model would discount FCFF at the wrong rate.
    if free_cash_flow_to_firm:
        if assumptions.wacc is None:
            raise EngineError(
                code="FCFF_WACC_MISMATCH",
                message="FCFF must be discounted at WACC, which was not supplied",
                field="wacc",
            )
        if assumptions.cost_of_equity is not None:
            _assert_consistent(assumptions, "FCFF_WACC_MISMATCH", "cost_of_equity")
    else:
        if assumptions.cost_of_equity is None:
            raise EngineError(
                code="FCFE_COST_OF_EQUITY_MISMATCH",
                message="FCFE must be discounted at the cost of equity, which was not supplied",
                field="cost_of_equity",
            )
        if assumptions.wacc is not None:
            _assert_consistent(assumptions, "FCFE_COST_OF_EQUITY_MISMATCH", "wacc")


#: Tolerance for the WACC ↔ cost-of-equity consistency check (PRD FR-2.2).
RATE_CONSISTENCY_TOLERANCE = 0.02


def _assert_consistent(assumptions: Assumptions, code: str, field: str) -> None:
    """WACC must equal the after-tax cost of equity within the tolerance."""

    if assumptions.wacc is None or assumptions.cost_of_equity is None:
        return
    expected = assumptions.cost_of_equity * (1 - assumptions.tax_rate)
    if abs(assumptions.wacc - expected) > RATE_CONSISTENCY_TOLERANCE:
        raise EngineError(
            code=code,
            message=(
                f"WACC {assumptions.wacc:.4f} is not consistent with the cost of equity "
                f"{assumptions.cost_of_equity:.4f} after tax "
                f"(expected {expected:.4f})"
            ),
            field=field,
        )


def validate_clean_surplus(
    bundle: InputBundle,
    opening_equity: float,
    net_income: float,
    dividends: float,
    closing_equity: float,
    tolerance: float = 0.02,
) -> None:
    """RIM/EVA clean-surplus check (PRD FR-2.2)."""

    expected = opening_equity + net_income - dividends
    if expected <= 0:
        return
    drift = abs(closing_equity - expected) / abs(expected)
    if drift > tolerance:
        raise EngineError(
            code="CLEAN_SURPLUS_VIOLATION",
            message=(
                f"clean-surplus check failed: expected closing equity {expected:,.0f}, "
                f"reported {closing_equity:,.0f} (drift {drift:.1%})"
            ),
            field="closing_equity",
        )


def validate_positive(value: float, name: str) -> float:
    if value <= 0:
        raise EngineError(
            code="NON_POSITIVE_DENOMINATOR",
            message=f"'{name}' must be strictly positive, got {value}",
            field=name,
        )
    return value
