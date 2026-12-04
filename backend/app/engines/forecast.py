"""Forecast derivation — building a real forecast from stored facts.

The engines need a forecast. In the demo it was a fixture; in production it must
come from the company's own history, which is exactly what the database holds:
one row per concept and period.

Everything here is a pure function over stored facts, so it is unit-testable
without a database and deterministic for a given input set.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.engines.inputs import Fact

#: Concepts whose values span a period (a "duration" fact).
DURATION_CONCEPTS = frozenset(
    {
        "revenue",
        "cost_of_revenue",
        "gross_profit",
        "operating_income",
        "net_income",
        "pretax_income",
        "tax_expense",
        "interest_expense",
        "rd_expense",
        "capex",
        "cfo",
        "d_and_a",
        "sbc",
        "eps_diluted",
        "eps_basic",
        "diluted_shares",
    }
)

#: Guard rails for the derived ratios.
MIN_REVENUE = 1.0
MAX_GROWTH = 0.35
MIN_GROWTH = -0.25


@dataclass
class DerivedForecast:
    """The forecast handed to the engines."""

    fcff_growth: float = 0.03
    tax_rate: float = 0.21
    fcff: float = 0.0
    capex_ratio: float = 0.05
    da_ratio: float = 0.03
    nwc_change: float = 0.0
    revenue_growth: float = 0.0
    operating_margin: float = 0.2
    beta: float | None = None
    risk_free_rate: float | None = None
    erp: float | None = None
    peer_median_exit_multiple: float | None = None
    industry: str | None = None
    industry_exact: bool | None = None
    nominal_gdp_growth: float | None = None
    wacc: float | None = None
    cost_of_equity: float | None = None
    source: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "fcff_growth": self.fcff_growth,
            "tax_rate": self.tax_rate,
            "fcff": self.fcff,
            "capex_ratio": self.capex_ratio,
            "da_ratio": self.da_ratio,
            "nwc_change": self.nwc_change,
            "revenue_growth": self.revenue_growth,
            "operating_margin": self.operating_margin,
            "beta": self.beta,
            "risk_free_rate": self.risk_free_rate,
            "erp": self.erp,
            "peer_median_exit_multiple": self.peer_median_exit_multiple,
            "industry": self.industry,
            "industry_exact": self.industry_exact,
            "nominal_gdp_growth": self.nominal_gdp_growth,
            "wacc": self.wacc,
            "cost_of_equity": self.cost_of_equity,
            "source": self.source,
            "notes": self.notes,
        }


def annual_values(series: list[Fact]) -> list[tuple[int, float]]:
    """The annual (FY) observations of a duration concept, oldest first."""

    rows: list[tuple[int, float]] = []
    for fact in series:
        if fact.period_end is None:
            continue
        if fact.fiscal_period not in (None, "FY"):
            continue
        rows.append((fact.period_end.year, fact.value))
    rows.sort(key=lambda row: row[0])
    # one value per year — the most recently filed wins
    by_year: dict[int, float] = {}
    for year, value in rows:
        by_year[year] = value
    return sorted(by_year.items())


def cagr(values: list[tuple[int, float]], periods: int = 3) -> float | None:
    """Compound annual growth rate over the last ``periods`` annual observations."""

    if len(values) < 2:
        return None
    window = values[-(periods + 1) :]
    (first_year, first), (last_year, last) = window[0], window[-1]
    years = last_year - first_year
    if years <= 0 or first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / years) - 1


def derive_forecast(
    facts: dict[str, Fact],
    *,
    history: dict[str, list[Fact]] | None = None,
    market: dict[str, Fact] | None = None,
    reference: dict[str, float] | None = None,
    default_tax_rate: float = 0.21,
) -> DerivedForecast:
    """Build the forecast from the stored facts.

    ``facts`` are the latest value per concept; ``history`` the full annual
    series per concept (used for growth and working-capital trends);
    ``market`` the stored price/rates; ``reference`` the stored Damodaran values
    (ERP, industry exit multiple).
    """

    history = history or {}
    market = market or {}
    reference = reference or {}
    forecast = DerivedForecast()

    revenue = facts.get("revenue")
    if revenue is None:
        forecast.notes.append("no revenue fact stored — the forecast falls back to defaults")
        forecast.source["revenue"] = "default"
    else:
        forecast.source["revenue"] = "financial_facts"
        series = annual_values(history.get("revenue", []))
        growth = cagr(series)
        if growth is None:
            forecast.notes.append(
                "not enough annual revenue history to derive a growth rate — using 3 %"
            )
            forecast.fcff_growth = 0.03
        else:
            forecast.revenue_growth = max(MIN_GROWTH, min(MAX_GROWTH, growth))
            forecast.fcff_growth = forecast.revenue_growth
            forecast.source["growth"] = "financial_facts:revenue cagr"

    # margins and tax from the latest annual period
    operating = facts.get("operating_income")
    if operating and revenue and revenue.value > MIN_REVENUE:
        forecast.operating_margin = operating.value / revenue.value
        forecast.source["operating_margin"] = "financial_facts"

    tax_expense = facts.get("tax_expense")
    pretax = facts.get("pretax_income")
    if tax_expense and pretax and pretax.value > MIN_REVENUE:
        forecast.tax_rate = max(0.0, min(0.6, tax_expense.value / pretax.value))
        forecast.source["tax_rate"] = "financial_facts"
    else:
        forecast.tax_rate = default_tax_rate
        forecast.source["tax_rate"] = "assumption library default"

    capex = facts.get("capex")
    if capex and revenue and revenue.value > MIN_REVENUE:
        forecast.capex_ratio = max(0.0, capex.value / revenue.value)
        forecast.source["capex"] = "financial_facts"

    d_and_a = facts.get("d_and_a") or facts.get("depreciation")
    if d_and_a and revenue and revenue.value > MIN_REVENUE:
        forecast.da_ratio = max(0.0, d_and_a.value / revenue.value)
        forecast.source["d_and"] = (
            "financial_facts:d_and_a" if facts.get("d_and_a") else "financial_facts:depreciation"
        )

    # Free cash flow to the firm.
    #
    # The preferred anchor is the company's own cash flow statement:
    # ``FCFF = CFO − capex + after-tax interest`` (the interest is added back to
    # unlever the cash flow). It is more robust than rebuilding FCFF from the
    # income statement, because a company that tags only "depreciation" (and not
    # "depreciation and amortisation") would otherwise lose its whole
    # non-cash charge. The income-statement build is the fallback.
    cfo = facts.get("cfo")
    interest = facts.get("interest_expense")
    if cfo is not None and capex is not None:
        forecast.fcff = cfo.value - capex.value
        if interest is not None:
            forecast.fcff += interest.value * (1 - forecast.tax_rate)
        forecast.source["fcff"] = "financial_facts:cfo − capex + after-tax interest"
    elif operating and revenue and revenue.value > MIN_REVENUE:
        nopat = operating.value * (1 - forecast.tax_rate)
        forecast.fcff = (
            nopat
            + (d_and_a.value if d_and_a else 0.0)
            - (capex.value if capex else 0.0)
            - forecast.nwc_change
        )
        forecast.source["fcff"] = "derived from the income statement"
    else:
        forecast.notes.append(
            "not enough history to derive a free cash flow — the DCF will be excluded"
        )

    # working-capital trend, when the history allows it
    forecast.nwc_change = _nwc_change(history)

    # market and reference inputs
    risk_free = market.get("risk_free_rate")
    if risk_free is not None:
        forecast.risk_free_rate = risk_free.value / 100.0  # the curve is in percent
        forecast.source["risk_free_rate"] = "market_inputs:ust_10y"

    if reference.get("erp") is not None:
        forecast.erp = reference["erp"]
        forecast.source["erp"] = "reference_datasets:equity_risk_premium"

    if reference.get("peer_median_exit_multiple") is not None:
        forecast.peer_median_exit_multiple = reference["peer_median_exit_multiple"]
        forecast.source["exit_multiple"] = "reference_datasets:industry_multiples"
    if reference.get("industry") is not None:
        forecast.industry = reference["industry"]
        forecast.industry_exact = reference.get("industry_exact")
        forecast.source["industry"] = "sic mapping"

    if reference.get("nominal_gdp_growth") is not None:
        forecast.nominal_gdp_growth = reference["nominal_gdp_growth"]
        forecast.source["nominal_gdp_growth"] = "macro_series"

    if reference.get("beta") is not None:
        forecast.beta = reference["beta"]
        forecast.source["beta"] = "reference_datasets:industry_betas"

    if forecast.risk_free_rate is not None and forecast.erp is not None:
        beta = forecast.beta if forecast.beta is not None else 1.0
        forecast.cost_of_equity = forecast.risk_free_rate + beta * forecast.erp
        forecast.wacc = forecast.cost_of_equity * (1 - forecast.tax_rate)
        forecast.source["wacc"] = "derived (CAPM)"

    return forecast


def _nwc_change(history: dict[str, list[Fact]]) -> float:
    """Change in net working capital between the last two annual balance sheets."""

    current_assets = history.get("current_assets")
    current_liabilities = history.get("current_liabilities")
    if not current_assets or not current_liabilities:
        return 0.0
    assets = annual_values(current_assets)
    liabilities = annual_values(current_liabilities)
    if len(assets) < 2 or len(liabilities) < 2:
        return 0.0
    now_nwc = assets[-1][1] - liabilities[-1][1]
    before_nwc = assets[-2][1] - liabilities[-2][1]
    return now_nwc - before_nwc


def implied_wacc(
    risk_free_rate: float | None,
    erp: float | None,
    beta: float | None,
    tax_rate: float,
    sector_wacc: float | None = None,
) -> float | None:
    """CAPM cost of equity and WACC, with the sector default as a fallback."""

    if sector_wacc is not None:
        return sector_wacc
    if risk_free_rate is None or erp is None:
        return None
    effective_beta = beta if beta is not None else 1.0
    cost_of_equity = risk_free_rate + effective_beta * erp
    return cost_of_equity * (1 - tax_rate)


def as_of_default() -> date:
    return date.today()
