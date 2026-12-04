"""Normalisers — turn a source payload into the rows the database stores.

Each extractor returns a payload shaped for *its* source; this module maps those
payloads onto the PRD's A7 tables:

===============  =========================================================
Source           Rows
===============  =========================================================
SEC ticker map   ``companies``
SEC submissions  ``companies`` + ``securities``
SEC company facts``financial_facts`` (one row per concept × period)
SEC frames       ``financial_facts`` (one row per filer)
Treasury curves  ``market_inputs`` (one row per tenor)
Yahoo quote      ``market_inputs`` (price) + ``market_inputs`` (history)
World Bank       ``macro_series``
Frankfurter      ``market_inputs`` (FX spot)
CoinGecko        ``market_inputs``
DefiLlama        ``market_inputs``
Damodaran        ``reference_datasets``
Ken French       ``reference_datasets``
EPA GHGRP        ``reference_datasets``
===============  =========================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from app.schemas.provenance import Provenance


@dataclass
class NormalizedBatch:
    """Rows produced by one normalisation pass."""

    companies: list[dict[str, Any]] = field(default_factory=list)
    securities: list[dict[str, Any]] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)
    market_inputs: list[dict[str, Any]] = field(default_factory=list)
    macro_series: list[dict[str, Any]] = field(default_factory=list)
    reference_rows: list[dict[str, Any]] = field(default_factory=list)
    dataset: dict[str, Any] | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def total_rows(self) -> int:
        return (
            len(self.companies)
            + len(self.securities)
            + len(self.facts)
            + len(self.market_inputs)
            + len(self.macro_series)
            + len(self.reference_rows)
        )


def _iso_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    text = str(value)
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[: len(fmt) + 6], fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _provenance_fields(provenance: Provenance | None) -> dict[str, Any]:
    if provenance is None:
        return {}
    return {
        "source_id": provenance.source_id,
        "retrieved_at": provenance.retrieval_ts,
        "version_hash": provenance.version_hash,
    }


# --------------------------------------------------------------------------- #
# SEC
# --------------------------------------------------------------------------- #


def normalize_sec_ticker_map(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    entries = payload if isinstance(payload, list) else []
    companies: dict[str, dict[str, Any]] = {}
    for entry in entries:
        ticker = (entry.get("ticker") or "").upper()
        if not ticker:
            continue
        cik = str(entry.get("cik") or "").zfill(10)
        company_id = f"cik_{cik}"
        company = companies.get(company_id)
        if company is None:
            company = {
                "id": company_id,
                "cik": cik,
                "ticker": ticker,
                "name": entry.get("title") or ticker,
                "source_id": ctx.get("source_id"),
                "version_hash": ctx.get("version_hash"),
                "payload": entry,
                "tickers": [],
            }
            companies[company_id] = company
        if ticker not in company["tickers"]:
            company["tickers"].append(ticker)

    batch.companies.extend(companies.values())
    batch.meta["companies"] = len(batch.companies)
    return batch


def normalize_sec_submissions(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    cik = str(payload.get("cik") or "").zfill(10)
    company_id = f"cik_{cik}" if cik else None
    batch.companies.append(
        {
            "id": company_id,
            "cik": cik or None,
            "name": payload.get("name"),
            "ticker": (payload.get("tickers") or [None])[0],
            "sector": payload.get("sicDescription"),
            "industry": payload.get("sic"),
            "sic": payload.get("sic"),
            "sic_description": payload.get("sicDescription"),
            "exchange": (payload.get("exchanges") or [None])[0],
            "entity_type": payload.get("entityType"),
            "fiscal_year_end": payload.get("fiscalYearEnd"),
            "country": payload.get("stateOfIncorporation"),
            "currency": "USD",
            "source_id": ctx.get("source_id"),
            "version_hash": ctx.get("version_hash"),
            "payload": payload,
        }
    )
    batch.meta["company_id"] = company_id
    return batch


def normalize_sec_facts(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    """One row per (concept × period), with the form type and accession number."""

    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    company_id = ctx.get("company_id")
    facts = payload.get("facts") or {}
    for concept, entry in facts.items():
        series = entry.get("series") or []
        for observation in series:
            batch.facts.append(
                {
                    "company_id": company_id,
                    "concept": concept,
                    "value": observation.get("value"),
                    "unit": observation.get("unit"),
                    "period_start": _iso_date(observation.get("start")),
                    "period_end": _iso_date(observation.get("end")),
                    "form_type": observation.get("form"),
                    "accession_no": observation.get("accession_no"),
                    "fiscal_year": observation.get("fy"),
                    "fiscal_period": observation.get("fp"),
                    "source_id": ctx.get("source_id"),
                    "version_hash": ctx.get("version_hash"),
                    "payload": {
                        "label": entry.get("label"),
                        "taxonomy": entry.get("taxonomy"),
                        "xbrl_concept": entry.get("concept"),
                        "filed": observation.get("filed"),
                        "frame": observation.get("frame"),
                    },
                }
            )
    batch.meta["company_id"] = company_id
    batch.meta["concepts"] = len(facts)
    return batch


def normalize_sec_frames(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    tag = payload.get("tag")
    unit = payload.get("uom") or payload.get("unit")
    frame = payload.get("ccp") or payload.get("frame")
    for row in payload.get("rows") or payload.get("data") or []:
        batch.facts.append(
            {
                "company_id": f"cik_{str(row.get('cik', 0)).zfill(10)}",
                "concept": f"{tag}:{frame}" if frame else str(tag),
                "value": row.get("val"),
                "unit": unit,
                "period_end": _iso_date(row.get("end")),
                "form_type": row.get("form"),
                "accession_no": row.get("accn"),
                "fiscal_year": row.get("fy"),
                "fiscal_period": row.get("fp"),
                "source_id": ctx.get("source_id"),
                "version_hash": ctx.get("version_hash"),
                "payload": {"frame": frame, "entity_name": row.get("entityName")},
            }
        )
    return batch


# --------------------------------------------------------------------------- #
# Rates, FX, quotes
# --------------------------------------------------------------------------- #

#: Treasury curve tenors mapped onto the normalised series names.
CURVE_SERIES: dict[str, str] = {
    "1 Mo": "ust_1m",
    "1.5 Month": "ust_1_5m",
    "2 Mo": "ust_2m",
    "3 Mo": "ust_3m",
    "4 Mo": "ust_4m",
    "6 Mo": "ust_6m",
    "1 Yr": "ust_1y",
    "2 Yr": "ust_2y",
    "3 Yr": "ust_3y",
    "5 Yr": "ust_5y",
    "7 Yr": "ust_7y",
    "10 Yr": "ust_10y",
    "20 Yr": "ust_20y",
    "30 Yr": "ust_30y",
}


def normalize_treasury_curve(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    curve = payload.get("curve") or {}
    as_of = _iso_date(payload.get("date"))
    for tenor, value in curve.items():
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        batch.market_inputs.append(
            {
                "series_id": CURVE_SERIES.get(tenor, f"ust_{tenor.lower().replace(' ', '_')}"),
                "category": "risk_free_rate",
                "as_of": as_of,
                "value": numeric,
                "unit": "percent",
                "source_id": ctx.get("source_id"),
                "retrieved_at": ctx.get("retrieved_at"),
                "ttl_class": ctx.get("ttl_class"),
                "version_hash": ctx.get("version_hash"),
                "payload": {"tenor": tenor, "curve_date": payload.get("date")},
            }
        )
    return batch


def normalize_market_quote(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    symbol = payload.get("symbol") or ctx.get("key")
    as_of = ctx.get("as_of")
    batch.market_inputs.append(
        {
            "series_id": f"price:{symbol}",
            "category": "market_data",
            "as_of": as_of,
            "value": payload.get("price"),
            "unit": payload.get("currency") or "USD",
            "source_id": ctx.get("source_id"),
            "retrieved_at": ctx.get("retrieved_at"),
            "ttl_class": ctx.get("ttl_class"),
            "version_hash": ctx.get("version_hash"),
            "payload": {
                "symbol": symbol,
                "exchange": payload.get("exchange"),
                "history_points": len(payload.get("history") or []),
            },
        }
    )
    for point in (payload.get("history") or [])[-365:]:
        batch.market_inputs.append(
            {
                "series_id": f"close:{symbol}",
                "category": "market_data",
                "as_of": _iso_date(point.get("date")),
                "value": point.get("close"),
                "unit": payload.get("currency") or "USD",
                "source_id": ctx.get("source_id"),
                "retrieved_at": ctx.get("retrieved_at"),
                "ttl_class": ctx.get("ttl_class"),
                "version_hash": ctx.get("version_hash"),
                "payload": {"symbol": symbol},
            }
        )
    return batch


def normalize_fx(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    base = payload.get("base") or "EUR"
    as_of = _iso_date(payload.get("date"))
    for quote, value in (payload.get("rates") or {}).items():
        batch.market_inputs.append(
            {
                "series_id": f"fx:{base}_{quote}",
                "category": "fx_spot",
                "as_of": as_of,
                "value": value,
                "unit": "rate",
                "source_id": ctx.get("source_id"),
                "retrieved_at": ctx.get("retrieved_at"),
                "ttl_class": ctx.get("ttl_class"),
                "version_hash": ctx.get("version_hash"),
                "payload": {"base": base, "quote": quote},
            }
        )
    return batch


def normalize_defi_tvl(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    slug = payload.get("slug") or ctx.get("key")
    batch.market_inputs.append(
        {
            "series_id": f"defi:{slug}:tvl",
            "category": "defi_metrics",
            "as_of": ctx.get("as_of"),
            "value": payload.get("tvl_usd"),
            "unit": "usd",
            "source_id": ctx.get("source_id"),
            "retrieved_at": ctx.get("retrieved_at"),
            "ttl_class": ctx.get("ttl_class"),
            "version_hash": ctx.get("version_hash"),
            "payload": {"slug": slug},
        }
    )
    return batch


def normalize_crypto(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    identifier = payload.get("id") or payload.get("symbol") or ctx.get("key")
    for field_name, series_suffix, unit in (
        ("price_usd", "price", "usd"),
        ("market_cap_usd", "market_cap", "usd"),
        ("total_volume_usd", "volume", "usd"),
        ("circulating_supply", "supply", "tokens"),
    ):
        if payload.get(field_name) is None:
            continue
        batch.market_inputs.append(
            {
                "series_id": f"crypto:{identifier}:{series_suffix}",
                "category": "crypto_market",
                "as_of": ctx.get("as_of"),
                "value": payload[field_name],
                "unit": unit,
                "source_id": ctx.get("source_id"),
                "retrieved_at": ctx.get("retrieved_at"),
                "ttl_class": ctx.get("ttl_class"),
                "version_hash": ctx.get("version_hash"),
                "payload": {"id": identifier, "symbol": payload.get("symbol")},
            }
        )
    return batch


def normalize_defi(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    slug = payload.get("slug") or ctx.get("key")
    batch.market_inputs.append(
        {
            "series_id": f"defi:{slug}:tvl",
            "category": "defi_metrics",
            "as_of": _iso_date(payload.get("date")),
            "value": payload.get("tvl_usd"),
            "unit": "usd",
            "source_id": ctx.get("source_id"),
            "retrieved_at": ctx.get("retrieved_at"),
            "ttl_class": ctx.get("ttl_class"),
            "version_hash": ctx.get("version_hash"),
            "payload": {"slug": slug, "chain": payload.get("chain"), "name": payload.get("name")},
        }
    )
    return batch


# --------------------------------------------------------------------------- #
# Macro
# --------------------------------------------------------------------------- #


def normalize_worldbank(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    indicator = payload.get("indicator")
    for record in payload.get("history") or []:
        if record.get("value") is None:
            continue
        batch.macro_series.append(
            {
                "series_id": f"{indicator}:{record.get('country')}",
                "country": record.get("country"),
                "indicator": indicator,
                "as_of": _iso_date(record.get("date")),
                "value": record.get("value"),
                "unit": ctx.get("unit") or "indicator",
                "source_id": ctx.get("source_id"),
                "retrieved_at": ctx.get("retrieved_at"),
                "version_hash": ctx.get("version_hash"),
            }
        )
    return batch


# --------------------------------------------------------------------------- #
# Reference datasets
# --------------------------------------------------------------------------- #


def normalize_damodaran_erp(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    """One row per (year, column) — the ERP vintage and its components."""

    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    columns = payload.get("columns") or {}
    for year, values in columns.items():
        for column, value in values.items():
            batch.reference_rows.append(
                {
                    "row_label": f"ERP {year}",
                    "col_label": column,
                    "value": value,
                    "unit": "percent",
                    "payload": {"year": year},
                }
            )
    batch.meta["dataset"] = "equity_risk_premium"
    return batch


def normalize_damodaran_betas(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    for industry in payload.get("industries") or []:
        for column, value in (industry.get("values") or {}).items():
            if value is None:
                continue
            batch.reference_rows.append(
                {
                    "row_label": f"{industry.get('region')} / {industry.get('industry')}",
                    "col_label": column,
                    "value": value,
                    "unit": "ratio",
                    "payload": {
                        "region": industry.get("region"),
                        "industry": industry.get("industry"),
                    },
                }
            )
    batch.meta["dataset"] = "industry_betas"
    return batch


def normalize_damodaran_country(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    for country in payload.get("countries") or []:
        for column, value in (country.get("values") or {}).items():
            if value is None:
                continue
            batch.reference_rows.append(
                {
                    "row_label": country.get("country"),
                    "col_label": column,
                    "value": value,
                    "unit": "percent",
                    "payload": {"rating": country.get("rating")},
                }
            )
    batch.meta["dataset"] = "country_risk_premium"
    return batch


def normalize_damodaran_multiples(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    for industry in payload.get("industries") or []:
        for column, value in (industry.get("values") or {}).items():
            if value is None:
                continue
            batch.reference_rows.append(
                {
                    "row_label": industry.get("industry"),
                    "col_label": column,
                    "value": value,
                    "unit": "multiple",
                    "payload": {"ev_ebitda": industry.get("ev_ebitda")},
                }
            )
    batch.meta["dataset"] = "industry_multiples"
    return batch


def normalize_fama_french(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    rows = payload.get("rows") or []
    for line in rows:
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 5:
            continue
        try:
            values = [float(part) for part in parts[1:]]
        except ValueError:
            continue
        for column, value in zip(("mkt_rf", "smb", "hml", "rf"), values, strict=False):
            batch.reference_rows.append(
                {
                    "row_label": parts[0],
                    "col_label": column,
                    "value": value,
                    "unit": "percent",
                    "payload": {"header": payload.get("header")},
                }
            )
    batch.meta["dataset"] = "fama_french_factors"
    return batch


def normalize_epa_ghgrp(payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    batch = NormalizedBatch()
    if not isinstance(payload, dict):
        return batch
    year = payload.get("year")
    for sheet in payload.get("sheets") or []:
        header = sheet.get("header") or []
        sheet_name = sheet.get("sheet")
        for row in sheet.get("rows") or []:
            label = row[0] if row else ""
            for index, column in enumerate(header):
                if index == 0 or index >= len(row):
                    continue
                try:
                    numeric = float(str(row[index]).replace(",", ""))
                except (TypeError, ValueError):
                    continue
                batch.reference_rows.append(
                    {
                        "row_label": str(label),
                        "col_label": f"{sheet_name}: {column}",
                        "value": numeric,
                        "unit": "metric_tco2e",
                        "payload": {"year": year, "sheet": sheet_name},
                    }
                )
    batch.meta["dataset"] = "epa_ghgrp"
    return batch


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #

NORMALIZERS = {
    "sec_ticker_map": normalize_sec_ticker_map,
    "edgar_submissions": normalize_sec_submissions,
    "edgar_submissions_zip": normalize_sec_submissions,
    "edgar_companyfacts": normalize_sec_facts,
    "edgar_companyconcept": normalize_sec_facts,
    "edgar_companyfacts_zip": normalize_sec_facts,
    "edgar_frames": normalize_sec_frames,
    "treasury_yield_curve_json": normalize_treasury_curve,
    "treasury_xml_curve": normalize_treasury_curve,
    "yahoo_chart": normalize_market_quote,
    "frankfurter_fx": normalize_fx,
    "coingecko_coin": normalize_crypto,
    "defillama_protocol": normalize_defi,
    "defillama_tvl": normalize_defi_tvl,
    "worldbank_indicator": normalize_worldbank,
    "damodaran_erp": normalize_damodaran_erp,
    "damodaran_betas": normalize_damodaran_betas,
    "damodaran_country_risk": normalize_damodaran_country,
    "damodaran_multiples": normalize_damodaran_multiples,
    "fama_french": normalize_fama_french,
    "epa_ghgrp": normalize_epa_ghgrp,
}


def normalize(parser: str | None, payload: Any, ctx: dict[str, Any]) -> NormalizedBatch:
    """Normalise a payload; unknown parsers yield an empty batch."""

    normaliser = NORMALIZERS.get(parser or "")
    if normaliser is None:
        batch = NormalizedBatch()
        batch.meta["unnormalised"] = True
        return batch
    return normaliser(payload, ctx)


def default_context(
    source_id: str,
    version_hash: str | None = None,
    *,
    key: str | None = None,
    company_id: str | None = None,
    as_of: date | None = None,
    retrieved_at: datetime | None = None,
    ttl_class: str | None = None,
) -> dict[str, Any]:
    """The context every normaliser receives."""

    return {
        "source_id": source_id,
        "version_hash": version_hash,
        "key": key,
        "company_id": company_id,
        "as_of": as_of or datetime.now(UTC).date(),
        "retrieved_at": retrieved_at or datetime.now(UTC).replace(tzinfo=None),
        "ttl_class": ttl_class,
    }
