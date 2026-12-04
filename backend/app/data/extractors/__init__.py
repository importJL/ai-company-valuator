"""Extractor factory — maps the registry's ``parser`` field onto a class.

Adding a vendor therefore requires **one YAML entry and one class**, never a
change to the cascade resolver (PRD A11 risk mitigation).
"""

from __future__ import annotations

from app.data.extractor import HttpExtractor, SourceExtractor
from app.data.extractors.damodaran import (
    DamodaranBetaExtractor,
    DamodaranCountryRiskExtractor,
    DamodaranErpExtractor,
    DamodaranMultiplesExtractor,
)
from app.data.extractors.edgar import (
    EdgarCompanyConceptExtractor,
    EdgarCompanyFactsExtractor,
    EdgarCompanyFactsZipExtractor,
    EdgarFramesExtractor,
    EdgarSubmissionsExtractor,
    EdgarSubmissionsZipExtractor,
    SecTickerMapExtractor,
)
from app.data.extractors.macro import (
    FrankfurterFxExtractor,
    FredCsvExtractor,
    FredSeriesExtractor,
    TreasuryXmlCurveExtractor,
    TreasuryYieldCurveExtractor,
    TreasuryYieldCurveJsonExtractor,
    WorldBankIndicatorExtractor,
)
from app.data.extractors.market import (
    CoinGeckoExtractor,
    DefiLlamaExtractor,
    DefiLlamaTvlExtractor,
    StooqQuoteExtractor,
    YahooChartExtractor,
)
from app.data.extractors.reference import (
    EpaGhgrpExtractor,
    FamaFrenchExtractor,
)

PARSERS: dict[str, type[SourceExtractor]] = {
    "edgar_companyfacts": EdgarCompanyFactsExtractor,
    "edgar_companyfacts_zip": EdgarCompanyFactsZipExtractor,
    "edgar_companyconcept": EdgarCompanyConceptExtractor,
    "edgar_submissions": EdgarSubmissionsExtractor,
    "edgar_submissions_zip": EdgarSubmissionsZipExtractor,
    "edgar_frames": EdgarFramesExtractor,
    "sec_ticker_map": SecTickerMapExtractor,
    "fred_series": FredSeriesExtractor,
    "fred_csv": FredCsvExtractor,
    "treasury_yield_curve": TreasuryYieldCurveExtractor,
    "treasury_yield_curve_json": TreasuryYieldCurveJsonExtractor,
    "treasury_xml_curve": TreasuryXmlCurveExtractor,
    "worldbank_indicator": WorldBankIndicatorExtractor,
    "frankfurter_fx": FrankfurterFxExtractor,
    "yahoo_chart": YahooChartExtractor,
    "stooq_quote": StooqQuoteExtractor,
    "coingecko_coin": CoinGeckoExtractor,
    "defillama_protocol": DefiLlamaExtractor,
    "defillama_tvl": DefiLlamaTvlExtractor,
    "damodaran_erp": DamodaranErpExtractor,
    "damodaran_betas": DamodaranBetaExtractor,
    "damodaran_country_risk": DamodaranCountryRiskExtractor,
    "damodaran_multiples": DamodaranMultiplesExtractor,
    "epa_ghgrp": EpaGhgrpExtractor,
    "fama_french": FamaFrenchExtractor,
}

#: Source ids that must never be contacted automatically (manual queue / paid).
NON_CONTACTABLE = {"manual_queue", "paid_reserved"}

#: A descriptive User-Agent with contact details — the SEC asks for one and
#: refuses traffic that omits it (its fair-access policy).
VALOR_UA = "VALOR/0.1 (research@example.com)"

#: Some consumer-facing endpoints (Yahoo, Damodaran, CoinGecko, …) reject
#: unfamiliar agents; they are contacted with a standard browser UA instead.
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

#: Parsers reached with the browser UA rather than the VALOR agent string.
BROWSER_UA_PARSERS = {
    "yahoo_chart",
    "stooq_quote",
    "coingecko_coin",
    "defillama_protocol",
    "defillama_tvl",
    "damodaran_erp",
    "damodaran_betas",
    "damodaran_country_risk",
    "damodaran_multiples",
    "worldbank_indicator",
    "frankfurter_fx",
    "fama_french",
    "epa_ghgrp",
    "treasury_yield_curve_json",
    "treasury_xml_curve",
}


def user_agent_for(parser: str | None, declared: str | None = None) -> str:
    """The User-Agent to use for a parser."""

    if parser in BROWSER_UA_PARSERS:
        return BROWSER_UA
    return declared or VALOR_UA


def build_extractor(
    parser: str | None,
    *,
    user_agent: str | None = None,
    credential_values: dict[str, str] | None = None,
) -> SourceExtractor | None:
    """Instantiate the extractor for a parser name (``None`` when unknown)."""

    if not parser:
        return None
    cls = PARSERS.get(parser)
    if cls is None:
        return None
    agent = user_agent_for(parser, user_agent)
    if issubclass(cls, HttpExtractor):
        values = {"VALOR_EDGAR_USER_AGENT": agent, **(credential_values or {})}
        return cls(user_agent=agent, credential_values=values)
    return cls()
