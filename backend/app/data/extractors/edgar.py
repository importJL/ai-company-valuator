"""EDGAR extractors — bulk-first XBRL company facts (PRD FR-1.4).

Design notes
------------
* **Bulk-first**: the nightly job pulls ``companyfacts.zip`` for every filer and
  stores it in the cold tier. The per-CIK ``companyconcept`` API is only used
  for entities that filed after the last rebuild.
* **Fair access**: the SEC asks for a declared User-Agent and caps traffic at
  10 requests/second. The governor enforces the cap; repeated ``403`` opens a
  circuit breaker.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any

from app.data.extractor import ExtractOutcome, HttpExtractor
from app.data.registry import SourceSpec
from app.schemas.provenance import SourceAttemptStatus

#: XBRL concepts mapped to the normalised fact names used by the engines.
CONCEPT_MAP: dict[str, str] = {
    "Revenues": "revenue",
    "RevenueFromContractWithCustomerExcludingAssessedTax": "revenue",
    "SalesRevenueNet": "revenue",
    "CostOfRevenue": "cost_of_revenue",
    "CostOfGoodsAndServicesSold": "cost_of_revenue",
    "GrossProfit": "gross_profit",
    "OperatingIncomeLoss": "operating_income",
    "ResearchAndDevelopmentExpense": "rd_expense",
    "NetIncomeLoss": "net_income",
    "ProfitLoss": "net_income",
    "EarningsPerShareDiluted": "eps_diluted",
    "EarningsPerShareBasic": "eps_basic",
    "Assets": "total_assets",
    "AssetsCurrent": "current_assets",
    "Liabilities": "total_liabilities",
    "LiabilitiesCurrent": "current_liabilities",
    "LiabilitiesNoncurrent": "noncurrent_liabilities",
    "StockholdersEquity": "equity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": "equity_incl_nci",
    "CashAndCashEquivalentsAtCarryingValue": "cash",
    "LongTermDebtNoncurrent": "long_term_debt",
    "LongTermDebtCurrent": "current_debt",
    "DebtCurrent": "current_debt",
    "PaymentsToAcquirePropertyPlantAndEquipment": "capex",
    "NetCashProvidedByUsedInOperatingActivities": "cfo",
    "DepreciationDepletionAndAmortization": "d_and_a",
    "ShareBasedCompensation": "sbc",
    "CommonStockSharesOutstanding": "shares_outstanding",
    "EntityCommonStockSharesOutstanding": "shares_outstanding",
    "WeightedAverageNumberOfDilutedSharesOutstanding": "diluted_shares",
    "MinorityInterest": "minority_interest",
    "PreferredStockValue": "preferred",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents": "cash_and_restricted",
    "Goodwill": "goodwill",
    "FiniteLivedIntangibleAssetsNet": "intangibles",
    "Depreciation": "depreciation",
    "InterestExpense": "interest_expense",
    "IncomeTaxExpenseBenefit": "tax_expense",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItems"
    "NoncontrollingInterest": "pretax_income",
}


def _pick_unit(entry: dict[str, Any]) -> tuple[str, float] | None:
    """Choose the unit of an XBRL fact (prefer USD, then shares, then the first)."""

    series = _pick_series(entry)
    if not series:
        return None
    latest = series[-1]
    return latest["unit"], latest["value"]


def _pick_series(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Every observation of one XBRL concept, with its period and provenance.

    The SEC returns the full history per concept; keeping it is what lets the
    database hold period_start / period_end / form_type / accession_no per fact
    (the PRD's ``financial_facts`` table) instead of a single latest value.
    """

    units = entry.get("units") or {}
    chosen: list[dict[str, Any]] = []
    chosen_unit: str | None = None
    for preferred in ("USD", "shares", "USD/shares", "pure"):
        if preferred in units and units[preferred]:
            chosen = units[preferred]
            chosen_unit = preferred
            break
    if not chosen:
        for unit, facts in units.items():
            if facts:
                chosen = facts
                chosen_unit = unit
                break

    series: list[dict[str, Any]] = []
    for fact in chosen:
        try:
            value = float(fact["val"])
        except (KeyError, TypeError, ValueError):
            continue
        series.append(
            {
                "value": value,
                "unit": chosen_unit,
                "start": fact.get("start"),
                "end": fact.get("end"),
                "form": fact.get("form"),
                "fy": fact.get("fy"),
                "fp": fact.get("fp"),
                "frame": fact.get("frame"),
                "accession_no": fact.get("accn"),
                "filed": fact.get("filed"),
            }
        )
    series.sort(key=lambda item: (item.get("end") or "", item.get("filed") or ""))
    return series


class EdgarCompanyFactsExtractor(HttpExtractor):
    """Parses ``companyfacts`` JSON into normalised facts."""

    name = "edgar_companyfacts"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid companyfacts JSON: {exc}")

        # Several XBRL tags can map to one normalised concept (Apple reports
        # revenue under both `Revenues` and `RevenueFromContract...`), so the
        # shared normaliser merges their observation series.
        facts = _normalise_facts(payload)

        if not facts:
            return ExtractOutcome.not_found("no mapped concepts in companyfacts")

        entity = payload.get("entityName") or payload.get("cik")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"entity": entity, "facts": facts, "cik": payload.get("cik")},
            as_of_date=datetime.now(UTC).date(),
            unit="mixed",
            raw=payload,
        )


class EdgarCompanyConceptExtractor(HttpExtractor):
    """Per-concept fallback for entities filed after the last bulk rebuild."""

    name = "edgar_companyconcept"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid companyconcept JSON: {exc}")
        concept = payload.get("tag") or ""
        normalized = CONCEPT_MAP.get(concept)
        if normalized is None:
            return ExtractOutcome.not_found(f"concept '{concept}' is not mapped")
        series = _pick_series(payload)
        if not series:
            return ExtractOutcome.not_found(f"no units for concept '{concept}'")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "facts": {
                    normalized: {
                        "concept": concept,
                        "taxonomy": payload.get("taxonomy"),
                        "unit": series[-1]["unit"],
                        "value": series[-1]["value"],
                        "series": series,
                    }
                }
            },
            as_of_date=datetime.now(UTC).date(),
            unit=series[-1]["unit"],
            raw=payload,
        )


class EdgarSubmissionsExtractor(HttpExtractor):
    """Company profile: name, SIC, exchange, fiscal year end, former names."""

    name = "edgar_submissions"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid submissions JSON: {exc}")
        if not payload.get("name"):
            return ExtractOutcome.not_found("submissions payload has no name")
        profile = {
            "name": payload.get("name"),
            "cik": payload.get("cik"),
            "sic": payload.get("sic"),
            "sic_description": payload.get("sicDescription"),
            "tickers": payload.get("tickers") or [],
            "exchanges": payload.get("exchanges") or [],
            "fiscal_year_end": payload.get("fiscalYearEnd"),
            "state_of_incorporation": payload.get("stateOfIncorporation"),
            "entity_type": payload.get("entityType"),
            "former_names": [f.get("name") for f in payload.get("formerNames") or []],
        }
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=profile,
            as_of_date=datetime.now(UTC).date(),
            unit=None,
            raw=payload,
        )


class SecTickerMapExtractor(HttpExtractor):
    """Company resolution by ticker (PRD A8 ``POST /companies/resolve``)."""

    name = "sec_ticker_map"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid ticker map JSON: {exc}")
        entries: list[dict[str, Any]] = []
        for row in payload.values() if isinstance(payload, dict) else []:
            entries.append(
                {
                    "cik": int(row.get("cik_str", 0)),
                    "ticker": (row.get("ticker") or "").upper(),
                    "title": row.get("title"),
                }
            )
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=entries,
            as_of_date=datetime.now(UTC).date(),
            unit="entries",
            raw=payload,
        )


def as_of_from_period(period_end: str | None) -> date:
    """Best-effort mapping from an XBRL period end to a date."""

    if not period_end:
        return datetime.now(UTC).date()
    try:
        return date.fromisoformat(period_end)
    except ValueError:
        return datetime.now(UTC).date()


class EdgarCompanyFactsZipExtractor(HttpExtractor):
    """Bulk ``companyfacts.zip`` — the nightly rebuild (PRD FR-1.4).

    The archive holds one JSON document per filer. The cold tier stores it
    verbatim; the per-entity read path slices it by CIK.
    """

    name = "edgar_companyfacts_zip"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        import io
        import zipfile

        try:
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                names = [n for n in archive.namelist() if n.endswith(".json")]
                if not names:
                    return ExtractOutcome.not_found("companyfacts.zip contained no JSON documents")
                with archive.open(names[0]) as handle:
                    payload = json.loads(handle.read().decode("utf-8"))
        except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid companyfacts.zip: {exc}")

        facts = _normalise_facts(payload)
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"entity": payload.get("entityName"), "cik": payload.get("cik"), "facts": facts},
            as_of_date=datetime.now(UTC).date(),
            unit="mixed",
            raw=payload,
        )


class EdgarSubmissionsZipExtractor(HttpExtractor):
    """Bulk ``submissions.zip`` — company profiles for every filer."""

    name = "edgar_submissions_zip"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        import io
        import zipfile

        try:
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                names = [n for n in archive.namelist() if n.endswith(".json")]
                if not names:
                    return ExtractOutcome.not_found("submissions.zip contained no JSON documents")
                with archive.open(names[0]) as handle:
                    payload = json.loads(handle.read().decode("utf-8"))
        except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid submissions.zip: {exc}")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=payload,
            as_of_date=datetime.now(UTC).date(),
            unit="profile",
            raw=payload,
        )


class EdgarFramesExtractor(HttpExtractor):
    """``frames`` endpoint — one XBRL fact for every filer in a period."""

    name = "edgar_frames"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid frames JSON: {exc}")
        data = payload.get("data") or []
        if not data:
            return ExtractOutcome.not_found("frames returned no rows")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"taxonomy": payload.get("taxonomy"), "tag": payload.get("tag"), "rows": data},
            as_of_date=datetime.now(UTC).date(),
            unit="facts",
            raw=payload,
        )


def _normalise_facts(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract the mapped concepts from a companyfacts document."""

    facts: dict[str, Any] = {}
    taxonomy = payload.get("facts") or {}
    for tax_key in ("us-gaap", "dei", "ifrs-full"):
        for concept, entry in (taxonomy.get(tax_key) or {}).items():
            normalized = CONCEPT_MAP.get(concept)
            if not normalized:
                continue
            series = _pick_series(entry)
            if not series:
                continue
            existing = facts.get(normalized)
            if existing is None:
                facts[normalized] = {
                    "concept": concept,
                    "taxonomy": tax_key,
                    "label": entry.get("label"),
                    "unit": series[-1]["unit"],
                    "value": series[-1]["value"],
                    "series": series,
                }
                continue
            # Several XBRL tags can map to one normalised concept (Apple reports
            # revenue under both `Revenues` and `RevenueFromContract...`). Merge
            # their observations so the database can pick the best period rather
            # than whichever tag happened to be parsed last.
            merged = _merge_series(existing["series"], series)
            facts[normalized] = {
                **existing,
                "series": merged,
                "value": merged[-1]["value"] if merged else existing["value"],
                "unit": merged[-1]["unit"] if merged else existing["unit"],
                "concepts": sorted({*existing.get("concepts", [existing["concept"]]), concept}),
            }
    return facts


def _merge_series(
    primary: list[dict[str, Any]], secondary: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Merge two observation series, de-duplicating on (start, end, value)."""

    seen = {(item.get("start"), item.get("end"), item.get("value")) for item in primary}
    merged = list(primary)
    for item in secondary:
        key = (item.get("start"), item.get("end"), item.get("value"))
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    merged.sort(key=lambda item: (item.get("end") or "", item.get("filed") or ""))
    return merged
