"""ENGINE_REGISTRY — the single place where a method id maps to an engine (PRD A3).

The PRD's method-coverage matrix lists 20+ methods. Engines that are
implemented are registered here; the remaining entries are declared in
:data:`METHOD_MATRIX` with ``implemented=False`` so the UI can show the full
coverage map and the API can return a clear "not yet implemented" reason
instead of a 404.

To add a method: implement :class:`app.engines.base.Engine`, register it here,
and add its golden test under ``backend/tests/engines/``.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.engines.base import Engine
from app.engines.cost.book import AdjustedNAVEngine, BookValueEngine, ReplacementCostEngine
from app.engines.hybrid.first_chicago import FirstChicagoEngine, VCMethodEngine
from app.engines.income.dcf import DDMEngine, EnterpriseDCFEngine, EquityDCFEngine
from app.engines.income.rim import RIMEngine
from app.engines.market.comps import PrecedentTransactionsEngine, TradingCompsEngine
from app.engines.simulation.monte_carlo import MonteCarloDCFEngine


@dataclass(frozen=True, slots=True)
class MethodSpec:
    """One row of the PRD A3 method-coverage matrix."""

    method: str
    family: str
    label: str
    implemented: bool
    value_basis: str = "enterprise"


#: The full matrix from PRD A3 — implementation status is the only thing that changes.
METHOD_MATRIX: tuple[MethodSpec, ...] = (
    # Income
    MethodSpec("capitalised_earnings", "income", "Capitalised Earnings", False, "equity"),
    MethodSpec("dcf_enterprise", "income", "Enterprise DCF", True, "enterprise"),
    MethodSpec("dcf_equity", "income", "Equity DCF", True, "equity"),
    MethodSpec("ddm", "income", "DDM (Gordon / two-stage)", True, "equity"),
    MethodSpec("rim", "income", "RIM / EVA", True, "equity"),
    MethodSpec("aeg", "income", "AEG", False, "equity"),
    MethodSpec("apv", "income", "APV", False, "enterprise"),
    # Market
    MethodSpec("trading_comps", "market", "Trading Comparables", True, "enterprise"),
    MethodSpec("precedent_txns", "market", "Precedent Transactions", True, "enterprise"),
    MethodSpec("lbo", "market", "LBO", False, "equity"),
    MethodSpec("sotp", "market", "Sum of the Parts", False, "enterprise"),
    # Cost
    MethodSpec("book_value", "cost", "Book Value", True, "equity"),
    MethodSpec("adjusted_nav", "cost", "Adjusted NAV", True, "equity"),
    MethodSpec("replacement_cost", "cost", "Replacement Cost", True, "equity"),
    MethodSpec("liquidation", "cost", "Liquidation Value", False, "equity"),
    # Hybrid
    MethodSpec("excess_earnings", "hybrid", "Excess Earnings", False, "enterprise"),
    MethodSpec("vc_method", "hybrid", "VC Method", True, "equity"),
    MethodSpec("first_chicago", "hybrid", "First Chicago", True, "enterprise"),
    MethodSpec("merton", "hybrid", "Merton (distressed)", False, "equity"),
    MethodSpec("real_options", "hybrid", "Real Options (BS + binomial)", False, "enterprise"),
    MethodSpec("berkus", "hybrid", "Berkus", False, "enterprise"),
    MethodSpec("scorecard", "hybrid", "Scorecard", False, "enterprise"),
    MethodSpec("risk_factor_summation", "hybrid", "Risk-Factor Summation", False, "enterprise"),
    # Probabilistic
    MethodSpec("monte_carlo_dcf", "simulation", "Monte Carlo DCF", True, "enterprise"),
    MethodSpec("scenario_sensitivity", "simulation", "Scenario / Sensitivity", False, "enterprise"),
    # New
    MethodSpec("esg_integrated", "emerging", "ESG-Integrated", False, "enterprise"),
    MethodSpec("ml_valuation", "emerging", "ML Valuation", False, "enterprise"),
    MethodSpec("fuzzy_valuation", "emerging", "Fuzzy Valuation", False, "enterprise"),
    # Digital
    MethodSpec("equation_of_exchange", "digital", "Equation of Exchange", False, "enterprise"),
    MethodSpec("nvt", "digital", "NVT Ratio", False, "enterprise"),
    MethodSpec("token_dcf", "digital", "Token DCF", False, "enterprise"),
    MethodSpec("metcalfe", "digital", "Metcalfe", False, "enterprise"),
    MethodSpec("safe_conversion", "digital", "SAFE Conversion", False, "equity"),
    # Unit economics
    MethodSpec("clv", "unit", "Customer Lifetime Value", False, "enterprise"),
    MethodSpec("human_capital", "unit", "Human Capital", False, "enterprise"),
)


def _build_engines() -> dict[str, Engine]:
    engines: list[Engine] = [
        EnterpriseDCFEngine(),
        EquityDCFEngine(),
        DDMEngine(),
        RIMEngine(),
        TradingCompsEngine(),
        PrecedentTransactionsEngine(),
        BookValueEngine(),
        AdjustedNAVEngine(),
        ReplacementCostEngine(),
        FirstChicagoEngine(),
        VCMethodEngine(),
        MonteCarloDCFEngine(),
    ]
    return {engine.method: engine for engine in engines}


#: Method id → engine instance.
ENGINE_REGISTRY: dict[str, Engine] = _build_engines()

#: Method id → coverage-matrix row (includes not-yet-implemented methods).
METHOD_SPECS: dict[str, MethodSpec] = {spec.method: spec for spec in METHOD_MATRIX}


def get_engine(method: str) -> Engine | None:
    return ENGINE_REGISTRY.get(method)


def implemented_methods() -> list[str]:
    return sorted(ENGINE_REGISTRY)


def all_methods() -> list[str]:
    return [spec.method for spec in METHOD_MATRIX]


def coverage() -> list[dict[str, object]]:
    """Coverage map used by the UI (Method coverage card) and the API."""

    rows: list[dict[str, object]] = []
    for spec in METHOD_MATRIX:
        engine = ENGINE_REGISTRY.get(spec.method)
        rows.append(
            {
                "method": spec.method,
                "family": spec.family,
                "label": spec.label,
                "value_basis": spec.value_basis,
                "implemented": spec.implemented,
                "engine_version": engine.version if engine else None,
                "required_categories": list(engine.required_categories) if engine else [],
            }
        )
    return rows
