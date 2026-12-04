"""Offline demo fixtures.

They let the whole stack — cascade, engines, ensemble, API and UI — run without
network access, and they are the seed of the frontend's first paint.

The numbers are synthetic but internally consistent: the same company appears in
the EDGAR-shaped facts, the peer set and the forecast, so the football field
and the reconciliation narrative look like a real run.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from app.schemas.provenance import ConfidenceFlag, Provenance, SourceAttempt, SourceAttemptStatus

DEMO_COMPANY: dict[str, object] = {
    "company_id": "c_demo_0001",
    "ticker": "VLOR",
    "cik": "0000000001",
    "name": "Valor Industries, Inc.",
    "sector": "Technology",
    "industry": "Application Software",
    "lifecycle_stage": "growth",
    "currency": "USD",
    "fiscal_year_end": "12-31",
}

DEMO_FACTS: dict[str, float] = {
    "revenue": 1_842_000_000,
    "cost_of_revenue": 552_600_000,
    "gross_profit": 1_289_400_000,
    "operating_income": 441_600_000,
    "net_income": 336_000_000,
    "total_assets": 3_180_000_000,
    "current_assets": 1_410_000_000,
    "total_liabilities": 1_052_000_000,
    "current_liabilities": 615_000_000,
    "equity": 2_128_000_000,
    "cash": 690_000_000,
    "long_term_debt": 520_000_000,
    "current_debt": 60_000_000,
    "capex": 138_000_000,
    "cfo": 512_000_000,
    "d_and_a": 96_000_000,
    "sbc": 121_000_000,
    "shares_outstanding": 214_000_000,
    "diluted_shares": 219_500_000,
    "minority_interest": 18_000_000,
    "preferred": 0,
    "goodwill": 640_000_000,
    "intangibles": 310_000_000,
    "interest_expense": 31_000_000,
    "tax_expense": 74_000_000,
    "pretax_income": 410_000_000,
    "eps_diluted": 1.53,
}

DEMO_MARKET: dict[str, float] = {
    "price": 48.60,
    "market_cap": 10_400_000_000,
    "shares_outstanding": 214_000_000,
}

DEMO_PEERS: list[dict[str, float]] = [
    {"ticker": "PEER", "ev_ebitda": 18.4, "ev_sales": 6.1, "pe": 31.2},
    {"ticker": "ALFA", "ev_ebitda": 22.7, "ev_sales": 7.4, "pe": 38.9},
    {"ticker": "BETA", "ev_ebitda": 15.9, "ev_sales": 5.2, "pe": 26.4},
    {"ticker": "GAMA", "ev_ebitda": 19.8, "ev_sales": 6.6, "pe": 33.1},
    {"ticker": "DELT", "ev_ebitda": 24.2, "ev_sales": 8.0, "pe": 41.5},
    {"ticker": "EPSI", "ev_ebitda": 17.3, "ev_sales": 5.8, "pe": 29.7},
]

DEMO_FORECAST: dict[str, object] = {
    "fcff_growth": 0.11,
    "fcff_range": 0.22,
    "tax_rate": 0.21,
    "nominal_gdp_growth": 0.04,
    "peer_median_exit_multiple": 20.0,
    "comps_metric": "ev_ebitda",
    "forecast_source": "analyst_consensus",
    "has_audited_filings": True,
    "has_unaudited": True,
    "days_since_data": 42,
    "n_labeled": 0,
    "scenarios": [
        {"name": "Bull", "probability": 0.25, "value": 12_900_000_000},
        {"name": "Base", "probability": 0.50, "value": 10_200_000_000},
        {"name": "Bear", "probability": 0.25, "value": 7_800_000_000},
    ],
    "precedent_transactions": [
        {"ticker": "ACQ1", "ev_ebitda": 21.5},
        {"ticker": "ACQ2", "ev_ebitda": 18.9},
        {"ticker": "ACQ3", "ev_ebitda": 24.1},
    ],
    "next_round_pre_money": 9_500_000_000,
    "next_round_investment": 250_000_000,
    "next_round_dilution": 0.06,
}


def demo_provenance() -> list[Provenance]:
    """Provenance records for the demo bundle (as if fetched from the registry)."""

    now = datetime.now(UTC)
    as_of = date.today()
    return [
        Provenance(
            source_id="edgar_companyfacts_bulk",
            category="financial_facts",
            retrieval_ts=now,
            as_of_date=as_of,
            version_hash="a91f3c7d20b45e18",
            confidence=ConfidenceFlag.FRESH,
            license="SEC public domain (US Government work)",
            redistribute=True,
            url="https://www.sec.gov/Archives/edgar/data/0000000001/companyfacts.zip",
        ),
        Provenance(
            source_id="market_quote",
            category="market_data",
            retrieval_ts=now,
            as_of_date=as_of,
            version_hash="c40d81be5f2a77c9",
            confidence=ConfidenceFlag.FRESH,
            license="Yahoo Finance — personal use only; NOT redistributable",
            redistribute=False,
            url="https://query1.finance.yahoo.com/v8/finance/chart/VLOR",
        ),
        Provenance(
            source_id="treasury_par_yield_curve",
            category="risk_free_rate",
            retrieval_ts=now,
            as_of_date=as_of,
            version_hash="77e21b90aa4c3f52",
            confidence=ConfidenceFlag.FRESH,
            license="US Treasury public domain",
            redistribute=True,
            url="https://home.treasury.gov/resource-center/data-chart-center/interest-rates",
        ),
        Provenance(
            source_id="damodaran_erp",
            category="equity_risk_premium",
            retrieval_ts=now,
            as_of_date=as_of,
            version_hash="5b6f27d0918ce443",
            confidence=ConfidenceFlag.CACHED,
            license="Damodaran — free for academic/commercial use with attribution",
            redistribute=True,
        ),
    ]


def demo_attempts() -> list[SourceAttempt]:
    """The cascade log of the demo run — one failure, one success, one cache hit."""

    now = datetime.now(UTC)
    return [
        SourceAttempt(
            run_id="run_demo",
            source_id="edgar_companyconcept",
            category="financial_facts",
            status=SourceAttemptStatus.NOT_FOUND,
            latency_ms=142.3,
            error_code="NOT_FOUND",
            detail="HTTP 404 — concept missing from the per-CIK API",
            retrieval_ts=now,
        ),
        SourceAttempt(
            run_id="run_demo",
            source_id="edgar_companyfacts_bulk",
            category="financial_facts",
            status=SourceAttemptStatus.SUCCESS,
            latency_ms=418.7,
            retrieval_ts=now,
            as_of_date=date.today(),
            version_hash="a91f3c7d20b45e18",
            confidence=ConfidenceFlag.FRESH,
            http_status=200,
        ),
        SourceAttempt(
            run_id="run_demo",
            source_id="market_quote",
            category="market_data",
            status=SourceAttemptStatus.SUCCESS,
            latency_ms=88.1,
            retrieval_ts=now,
            as_of_date=date.today(),
            version_hash="c40d81be5f2a77c9",
            confidence=ConfidenceFlag.FRESH,
            http_status=200,
        ),
        SourceAttempt(
            run_id="run_demo",
            source_id="treasury_par_yield_curve",
            category="risk_free_rate",
            status=SourceAttemptStatus.SUCCESS,
            latency_ms=61.9,
            retrieval_ts=now,
            as_of_date=date.today(),
            version_hash="77e21b90aa4c3f52",
            confidence=ConfidenceFlag.FRESH,
            http_status=200,
        ),
    ]
