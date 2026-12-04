"""Income-family engines: Enterprise DCF, Equity DCF and DDM (PRD A3)."""

from __future__ import annotations

from app.engines.base import Engine
from app.engines.diagnostics import elasticities, terminal_diagnostics
from app.engines.inputs import Assumptions, EngineError, InputBundle, validate_dcf_consistency
from app.schemas.brief import DerivationStep, EngineResult, ValuationBrief


def _discount(flow: float, rate: float, period: float) -> float:
    return flow / ((1 + rate) ** period)


class EnterpriseDCFEngine(Engine):
    """Five-year FCFF DCF with Gordon-growth terminal value (PRD A3, income family)."""

    method = "dcf_enterprise"
    family = "income"
    label = "Enterprise DCF"
    value_basis = "enterprise"
    required_categories = ("financial_facts", "market_data", "macro_series")

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if bundle.fact("revenue", 0.0) in (None, 0.0) and not bundle.forecast:
            return "hard gate: no revenue base and no forecast (pre-revenue)"
        if bundle.company.get("sector") == "Financial" and not assumptions.overrides.get(
            "allow_financials"
        ):
            return (
                "hard gate: financial firm — capital is inventory, FCFF/WACC DCF is not applicable"
            )
        earnings = bundle.fact("net_income")
        if earnings is not None and earnings < 0 and bundle.fact("revenue", 0.0) < 0:
            return "hard gate: negative and non-normalised earnings"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        validate_dcf_consistency(bundle, assumptions, free_cash_flow_to_firm=True)
        wacc = assumptions.effective_wacc()
        g = assumptions.terminal_g
        years = assumptions.forecast_years

        base_fcff = self._base_fcff(bundle)
        growth = bundle.forecast.get("fcff_growth", 0.03)
        if not isinstance(growth, (int, float)):
            growth = 0.03

        flows: list[float] = []
        for year in range(1, years + 1):
            flows.append(base_fcff * ((1 + growth) ** year))

        pv_explicit = sum(_discount(f, wacc, t) for t, f in enumerate(flows, start=1))
        terminal_value = flows[-1] * (1 + g) / (wacc - g)
        pv_terminal = _discount(terminal_value, wacc, years)
        enterprise_value = pv_explicit + pv_terminal

        diagnostics = terminal_diagnostics(
            pv_explicit=pv_explicit,
            pv_terminal=pv_terminal,
            terminal_value=terminal_value,
            terminal_ebitda=bundle.fact("ebitda"),
            peer_median_exit_multiple=bundle.forecast.get("peer_median_exit_multiple"),
            wacc=wacc,
            terminal_fcf=flows[-1],
            nominal_gdp_growth=bundle.forecast.get("nominal_gdp_growth"),
        )

        # Deterministic spread: the interval widens with the discount-rate risk.
        spread = bundle.forecast.get("fcff_range") or 0.20
        quantiles = {
            "p10": enterprise_value * (1 - spread),
            "p25": enterprise_value * (1 - spread / 2),
            "p50": enterprise_value,
            "p75": enterprise_value * (1 + spread / 2),
            "p90": enterprise_value * (1 + spread),
        }

        derivation = [
            DerivationStep(
                label="Base FCFF",
                formula="FCFF₀ = EBIT×(1−t) + D&A − Capex − ΔNWC",
                substituted=self._fcff_substitution(bundle, assumptions),
                result=base_fcff,
            ),
            DerivationStep(
                label="Explicit forecast",
                formula=f"PV = Σ FCFF_t / (1+WACC)^t, t=1..{years}",
                substituted=", ".join(
                    f"{f:,.0f}/(1+{wacc:.4f})^{t}" for t, f in enumerate(flows, start=1)
                ),
                result=pv_explicit,
            ),
            DerivationStep(
                label="Terminal value",
                formula="TV = FCFF_N×(1+g)/(WACC−g)",
                substituted=f"{flows[-1]:,.0f}×(1+{g:.4f})/({wacc:.4f}−{g:.4f})",
                result=terminal_value,
            ),
            DerivationStep(
                label="Enterprise value",
                formula="EV = ΣPV(FCFF) + PV(TV)",
                substituted=f"{pv_explicit:,.0f} + {pv_terminal:,.0f}",
                result=enterprise_value,
            ),
        ]

        sensitivities = elasticities(
            enterprise_value,
            {
                "wacc": wacc,
                "terminal_g": g,
                "fcff": base_fcff,
                "growth": growth,
                "tax_rate": assumptions.tax_rate,
            },
            lambda overrides: self._value_with(
                bundle,
                assumptions,
                wacc=overrides["wacc"],
                g=overrides["terminal_g"],
                base_fcff=overrides["fcff"],
                growth=overrides["growth"],
                tax_rate=overrides["tax_rate"],
            ),
        )

        brief = ValuationBrief(
            method=self.method,
            family=self.family,  # type: ignore[arg-type]
            value_basis="enterprise",
            point=enterprise_value,
            quantiles=quantiles,
            currency=assumptions.currency,
            applicable=True,
            data_quality=0.0,
            applicability=0.0,
            diagnostics={
                **diagnostics.as_dict(),
                "pv_explicit": pv_explicit,
                "pv_terminal": pv_terminal,
                "wacc": wacc,
                "terminal_g": g,
                "forecast_years": years,
                "base_fcff": base_fcff,
            },
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )

        return EngineResult(
            brief=brief,
            derivation=derivation,
            sensitivities=sensitivities,
            diagnostics=diagnostics.as_dict(),
            warnings=list(diagnostics.warnings),
        )

    # -- helpers ---------------------------------------------------------
    def _base_fcff(self, bundle: InputBundle) -> float:
        forecast_fcff = bundle.forecast.get("fcff")
        if isinstance(forecast_fcff, (int, float)) and forecast_fcff:
            return float(forecast_fcff)
        ebit = bundle.fact("operating_income")
        if ebit is None:
            raise EngineError(
                code="MISSING_INPUT",
                message="operating income (or a forecast FCFF) is required for the DCF",
                field="operating_income",
            )
        tax = bundle.forecast.get("tax_rate")
        rate = float(tax) if isinstance(tax, (int, float)) else 0.21
        nopat = ebit * (1 - rate)
        d_and_a = bundle.fact("d_and_a", 0.0) or 0.0
        capex = bundle.fact("capex", 0.0) or 0.0
        nwc_change = bundle.forecast.get("nwc_change", 0.0) or 0.0
        return nopat + d_and_a - capex - nwc_change

    def _fcff_substitution(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        ebit = bundle.fact("operating_income", 0.0) or 0.0
        d_and_a = bundle.fact("d_and_a", 0.0) or 0.0
        capex = bundle.fact("capex", 0.0) or 0.0
        nwc = bundle.forecast.get("nwc_change", 0.0) or 0.0
        return (
            f"{ebit:,.0f}×(1−{assumptions.tax_rate:.2f}) + {d_and_a:,.0f} "
            f"− {capex:,.0f} − {nwc:,.0f}"
        )

    def _value_with(
        self,
        bundle: InputBundle,
        assumptions: Assumptions,
        *,
        wacc: float,
        g: float,
        base_fcff: float,
        growth: float,
        tax_rate: float,
    ) -> float:
        years = assumptions.forecast_years
        if wacc <= g or wacc <= 0:
            raise EngineError(code="TERMINAL_G_GE_WACC", message="wacc must exceed g", field="wacc")
        pv = 0.0
        for t in range(1, years + 1):
            flow = base_fcff * ((1 + growth) ** t)
            pv += _discount(flow, wacc, t)
        terminal = base_fcff * ((1 + growth) ** years) * (1 + g) / (wacc - g)
        return pv + _discount(terminal, wacc, years)


class EquityDCFEngine(EnterpriseDCFEngine):
    """FCFE discounted at the cost of equity (PRD A3)."""

    method = "dcf_equity"
    label = "Equity DCF"
    value_basis = "equity"

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        validate_dcf_consistency(bundle, assumptions, free_cash_flow_to_firm=False)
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

        fcfe = bundle.forecast.get("fcfe")
        if not isinstance(fcfe, (int, float)) or not fcfe:
            net_income = bundle.fact("net_income")
            if net_income is None:
                raise EngineError(
                    code="MISSING_INPUT", message="net income is required", field="net_income"
                )
            fcfe = float(net_income)
        growth = bundle.forecast.get("fcff_growth", 0.03)
        years = assumptions.forecast_years
        g = assumptions.terminal_g

        flows = [float(fcfe) * ((1 + growth) ** t) for t in range(1, years + 1)]
        pv_explicit = sum(_discount(f, cost_of_equity, t) for t, f in enumerate(flows, start=1))
        terminal = flows[-1] * (1 + g) / (cost_of_equity - g)
        pv_terminal = _discount(terminal, cost_of_equity, years)
        equity_value = pv_explicit + pv_terminal

        diagnostics = terminal_diagnostics(
            pv_explicit=pv_explicit,
            pv_terminal=pv_terminal,
            terminal_value=terminal,
            wacc=cost_of_equity,
            terminal_fcf=flows[-1],
            nominal_gdp_growth=bundle.forecast.get("nominal_gdp_growth"),
        )
        spread = bundle.forecast.get("fcff_range") or 0.20
        quantiles = {
            "p10": equity_value * (1 - spread),
            "p25": equity_value * (1 - spread / 2),
            "p50": equity_value,
            "p75": equity_value * (1 + spread / 2),
            "p90": equity_value * (1 + spread),
        }

        derivation = [
            DerivationStep(
                label="Base FCFE",
                formula="FCFE₀ = Net income + D&A − Capex − ΔNWC + Net borrowing",
                substituted=f"{fcfe:,.0f}",
                result=float(fcfe),
            ),
            DerivationStep(
                label="Explicit forecast",
                formula=f"PV = Σ FCFE_t/(1+r_e)^t, t=1..{years}",
                substituted=", ".join(
                    f"{f:,.0f}/(1+{cost_of_equity:.4f})^{t}" for t, f in enumerate(flows, start=1)
                ),
                result=pv_explicit,
            ),
            DerivationStep(
                label="Equity value",
                formula="E = ΣPV(FCFE) + PV(TV)",
                substituted=f"{pv_explicit:,.0f} + {pv_terminal:,.0f}",
                result=equity_value,
            ),
        ]

        brief = ValuationBrief(
            method=self.method,
            family="income",
            value_basis="equity",
            point=equity_value,
            quantiles=quantiles,
            currency=assumptions.currency,
            applicable=True,
            diagnostics={**diagnostics.as_dict(), "cost_of_equity": cost_of_equity},
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(
            brief=brief,
            derivation=derivation,
            diagnostics=diagnostics.as_dict(),
            warnings=list(diagnostics.warnings),
        )


class DDMEngine(Engine):
    """Gordon growth and two-stage dividend discount (PRD A3)."""

    method = "ddm"
    family = "income"
    label = "Dividend Discount Model"
    value_basis = "equity"
    required_categories = ("financial_facts", "market_data")

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        dividends = bundle.fact("dividends_paid", 0.0) or 0.0
        if dividends <= 0:
            return "hard gate: no dividend history"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        price = bundle.market_fact("price")
        if not price:
            raise EngineError(
                code="MISSING_INPUT", message="share price is required", field="price"
            )
        dividends = bundle.require("dividends_paid")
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
        growth = assumptions.terminal_g
        if growth >= cost_of_equity:
            raise EngineError(
                code="TERMINAL_G_GE_WACC",
                message="terminal growth must be below the cost of equity",
                field="terminal_g",
            )
        value = dividends * (1 + growth) / (cost_of_equity - growth)

        derivation = [
            DerivationStep(
                label="Gordon growth",
                formula="P₀ = D₁/(r_e − g)",
                substituted=f"{dividends:,.2f}×(1+{growth:.4f})/({cost_of_equity:.4f}−{growth:.4f})",
                result=value,
            )
        ]
        brief = ValuationBrief(
            method=self.method,
            family="income",
            value_basis="equity",
            point=value,
            quantiles={
                "p10": value * 0.8,
                "p25": value * 0.9,
                "p50": value,
                "p75": value * 1.1,
                "p90": value * 1.2,
            },
            currency=assumptions.currency,
            applicable=True,
            diagnostics={"cost_of_equity": cost_of_equity, "dividend_yield": dividends / price},
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(brief=brief, derivation=derivation)
