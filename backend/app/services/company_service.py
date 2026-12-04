"""Company service — resolve a ticker, make sure its data is there, and build the bundle.

This is the bridge between the *data layer* and the *calculation layer* for a
real company:

1. **Resolve** a ticker against the locally stored SEC ticker map. A ticker that
   is new triggers a refresh of that map, so a company VALOR has never seen can
   be pulled in on demand.
2. **Ensure** the data exists and is fresh: the company profile, the financial
   facts, the market quote and the benchmark series are downloaded when they are
   missing or past their TTL, and skipped when they are good.
3. **Report** what happened — per input, with a status and a reason, so a
   failure is visible to the user instead of silently producing a thin
   valuation (PRD FR-1.2, FR-5.1, AC-4).
4. **Build** the :class:`InputBundle` the engines consume, with a forecast
   derived from the company's own history rather than from a fixture.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from app.data.sic import industry_for_sic, match_industry
from app.engines.forecast import DerivedForecast, derive_forecast
from app.engines.inputs import Assumptions, Fact, InputBundle
from app.schemas.provenance import ConfidenceFlag, Provenance, SourceAttemptStatus

logger = logging.getLogger("valor.companies")

#: The benchmark used for the beta regression.
BENCHMARK_SYMBOL = "^GSPC"


class InputState(StrEnum):
    """The state of one input for a company."""

    FRESH = "FRESH"
    """Retrieved recently — within the source's TTL."""

    STALE = "STALE"
    """Present but past its TTL; a refresh was attempted or is pending."""

    MISSING = "MISSING"
    """Never downloaded."""

    FAILED = "FAILED"
    """The download or the extraction failed — the reason is reported."""

    SKIPPED = "SKIPPED"
    """Not applicable or deliberately not fetched (manual queue, reserved)."""


@dataclass
class InputSpec:
    """What an input needs and how fresh it has to be."""

    key: str
    label: str
    source_id: str
    category: str
    ttl_seconds: int
    key_template: str = ""
    required: bool = True
    description: str = ""


#: The inputs a valuation needs. The TTLs come from the source registry.
INPUT_SPECS: tuple[InputSpec, ...] = (
    InputSpec(
        key="company_profile",
        label="Company profile",
        source_id="edgar_submissions_api",
        category="company_profile",
        ttl_seconds=86_400,
        key_template="cik={cik}",
        description="Identity, SIC code, exchange and fiscal year end.",
    ),
    InputSpec(
        key="financial_facts",
        label="Financial facts",
        source_id="edgar_companyfacts_api",
        category="financial_facts",
        ttl_seconds=86_400,
        key_template="cik={cik}",
        description="The XBRL facts the engines read.",
    ),
    InputSpec(
        key="market_quote",
        label="Market quote",
        source_id="market_quote",
        category="market_data",
        ttl_seconds=3_600,
        key_template="{ticker}",
        description="Price and price history for the per-share and beta inputs.",
    ),
    InputSpec(
        key="benchmark_prices",
        label="Benchmark prices",
        source_id="market_quote",
        category="market_data",
        ttl_seconds=86_400,
        key_template=BENCHMARK_SYMBOL,
        required=False,
        description="The index series used for the beta regression.",
    ),
)

#: The peer set is derived rather than downloaded, but it has a state like the
#: other inputs so the UI can say "no peer set yet" instead of silently
#: falling back to an industry average.
PEERS_INPUT = InputSpec(
    key="peers",
    label="Peer set",
    source_id="edgar_submissions_api",
    category="company_profile",
    ttl_seconds=604_800,
    required=False,
    description="Same-industry companies, used by the comparables engine.",
)


@dataclass
class InputStatus:
    """The outcome for one input."""

    key: str
    label: str
    state: InputState
    source_id: str | None = None
    rows: int = 0
    retrieved_at: datetime | None = None
    age_hours: float | None = None
    version_hash: str | None = None
    reason: str | None = None
    detail: str | None = None
    action: str | None = None
    required: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "state": self.state.value,
            "required": self.required,
            "source_id": self.source_id,
            "rows": self.rows,
            "retrieved_at": self.retrieved_at.isoformat() if self.retrieved_at else None,
            "age_hours": round(self.age_hours, 2) if self.age_hours is not None else None,
            "version_hash": self.version_hash,
            "reason": self.reason,
            "detail": self.detail,
            "action": self.action,
        }


@dataclass
class AcquisitionReport:
    """What the data layer managed to deliver for one company."""

    ticker: str
    company_id: str | None = None
    company_name: str | None = None
    as_of: date = field(default_factory=date.today)
    inputs: list[InputStatus] = field(default_factory=list)
    resolved_by: str = "database"

    @property
    def failures(self) -> list[InputStatus]:
        return [item for item in self.inputs if item.state is InputState.FAILED]

    @property
    def missing(self) -> list[InputStatus]:
        return [item for item in self.inputs if item.state is InputState.MISSING]

    @property
    def usable(self) -> bool:
        return any(item.state is InputState.FRESH for item in self.inputs)

    @property
    def problems(self) -> list[str]:
        """Human-readable problems, for the UI banner."""

        messages: list[str] = []
        for item in self.inputs:
            if item.state is InputState.FAILED:
                messages.append(
                    f"{item.label}: {item.reason or 'could not be downloaded'}"
                    + (f" — {item.detail}" if item.detail else "")
                )
            elif item.state is InputState.MISSING and item.required:
                messages.append(f"{item.label}: not available and could not be downloaded")
        return messages

    def as_dict(self) -> dict[str, Any]:
        return {
            "ticker": self.ticker,
            "company_id": self.company_id,
            "company_name": self.company_name,
            "as_of": self.as_of.isoformat(),
            "resolved_by": self.resolved_by,
            "usable": self.usable,
            "inputs": [item.as_dict() for item in self.inputs],
            "problems": self.problems,
        }


class TickerNotFound(LookupError):
    """The ticker is not in the SEC ticker map."""

    def __init__(self, ticker: str, suggestions: list[str] | None = None) -> None:
        message = f"no SEC record for ticker '{ticker}'"
        if suggestions:
            message += f" — did you mean {', '.join(suggestions)}?"
        super().__init__(message)
        self.ticker = ticker
        self.suggestions = suggestions or []


class CompanyService:
    """Resolve, acquire and build bundles for real companies."""

    def __init__(
        self,
        storage,  # noqa: ANN001 - app.storage.repository.Storage
        ingestor,  # noqa: ANN001 - app.ingest.pipeline.Ingestor
        registry,  # noqa: ANN001 - app.data.registry.Registry
        *,
        default_tax_rate: float = 0.21,
    ) -> None:
        self.storage = storage
        self.ingestor = ingestor
        self.registry = registry
        self.default_tax_rate = default_tax_rate

    # -- resolution -------------------------------------------------------
    def resolve(self, ticker: str, *, refresh: bool = True) -> dict[str, Any]:
        """Resolve a ticker to a stored company, refreshing the map when needed."""

        symbol = ticker.strip().upper()
        if not symbol:
            raise TickerNotFound(ticker)

        company = self.storage.companies.find_by_ticker(symbol)
        if company is not None:
            return company

        if refresh:
            # The ticker map is cold-tier; refresh it so a new ticker can be found.
            logger.info("ticker '%s' unknown locally — refreshing the SEC ticker map", symbol)
            self._sync_source("sec_ticker_map", "")
            company = self.storage.companies.find_by_ticker(symbol)

        if company is None:
            raise TickerNotFound(symbol, self._suggest(symbol))
        return company

    async def resolve_async(self, ticker: str, *, refresh: bool = True) -> dict[str, Any]:
        """Resolve a ticker from async code, awaiting any ticker-map refresh."""

        symbol = ticker.strip().upper()
        if not symbol:
            raise TickerNotFound(ticker)

        company = self.storage.companies.find_by_ticker(symbol)
        if company is not None:
            return company

        if refresh:
            logger.info("ticker '%s' unknown locally — refreshing the SEC ticker map", symbol)
            await self.ingestor.ingest("sec_ticker_map", "", force=True)
            company = self.storage.companies.find_by_ticker(symbol)

        if company is None:
            raise TickerNotFound(symbol, self._suggest(symbol))
        return company

    def _suggest(self, symbol: str, limit: int = 5) -> list[str]:
        """Close ticker matches, to make a typo obvious."""

        candidates: list[str] = []
        for company in self.storage.companies.list_all(limit=2000):
            name = (company.get("name") or "").upper()
            if symbol[:2] and symbol[:2] in name:
                candidates.append(company.get("ticker") or company.get("id"))
            if len(candidates) >= limit:
                break
        return candidates[:limit]

    # -- acquisition ------------------------------------------------------
    async def ensure_data(
        self,
        ticker: str,
        as_of: date | None = None,
        *,
        force: bool = False,
        company: dict[str, Any] | None = None,
    ) -> AcquisitionReport:
        """Make sure the company's data exists and is fresh; report the outcome."""

        as_of = as_of or date.today()
        company = company or await self.resolve_async(ticker)
        company_id = str(company["id"])
        symbol = (company.get("ticker") or ticker).upper()
        cik = (company.get("cik") or "").lstrip("CIK").lstrip("0").zfill(10)

        report = AcquisitionReport(
            ticker=symbol,
            company_id=company_id,
            company_name=company.get("name"),
            as_of=as_of,
        )

        for spec in INPUT_SPECS:
            status = await self._ensure_input(spec, company_id, symbol, cik, force=force)
            report.inputs.append(status)
            self.storage.acquisitions.record(
                {
                    "company_id": company_id,
                    "input_key": spec.key,
                    "source_id": spec.source_id,
                    "status": status.state.value,
                    "as_of": as_of,
                    "retrieved_at": status.retrieved_at,
                    "age_hours": status.age_hours,
                    "rows": status.rows,
                    "version_hash": status.version_hash,
                    "reason": status.reason,
                    "detail": status.detail,
                }
            )

        report.inputs.append(self._peer_status(company_id))
        return report

    def _peer_status(self, company_id: str) -> InputStatus:
        """The state of the peer set — derived, never downloaded."""

        peers = self.build_peers(company_id)
        with_multiples = [peer for peer in peers if peer.get("ev_ebitda")]
        if with_multiples:
            return InputStatus(
                key=PEERS_INPUT.key,
                label=PEERS_INPUT.label,
                state=InputState.FRESH,
                source_id=PEERS_INPUT.source_id,
                rows=len(with_multiples),
                action="derived",
                detail=f"{len(with_multiples)} peers with multiples of {len(peers)} candidates",
                required=False,
            )
        if peers:
            return InputStatus(
                key=PEERS_INPUT.key,
                label=PEERS_INPUT.label,
                state=InputState.STALE,
                source_id=PEERS_INPUT.source_id,
                rows=len(peers),
                action="derived",
                required=False,
                reason="peer prices are missing",
                detail=(
                    f"{len(peers)} same-industry companies found, but without prices the "
                    "comparables engine falls back to the industry average"
                ),
            )
        return InputStatus(
            key=PEERS_INPUT.key,
            label=PEERS_INPUT.label,
            state=InputState.MISSING,
            source_id=PEERS_INPUT.source_id,
            required=False,
            reason="no peer set yet",
            detail=(
                "the industry's SIC code is not stored yet — the comparables engine "
                "falls back to the Damodaran industry average"
            ),
        )

    async def _ensure_input(
        self,
        spec: InputSpec,
        company_id: str,
        symbol: str,
        cik: str,
        *,
        force: bool,
    ) -> InputStatus:
        current = self.storage.acquisitions.latest(company_id, spec.key)
        age_hours = _age_hours(current.get("retrieved_at") if current else None)
        fresh = (
            current is not None
            and current.get("status") == InputState.FRESH.value
            and age_hours is not None
            and age_hours * 3600 < spec.ttl_seconds
        )

        if fresh and not force:
            return InputStatus(
                key=spec.key,
                label=spec.label,
                state=InputState.FRESH,
                source_id=spec.source_id,
                rows=int(current.get("rows") or 0),
                retrieved_at=current.get("retrieved_at"),
                age_hours=age_hours,
                version_hash=current.get("version_hash"),
                action="cached",
                required=spec.required,
            )

        key = spec.key_template.format(cik=cik, ticker=symbol) if spec.key_template else symbol
        result = await self.ingestor.ingest(spec.source_id, key, company_id=company_id, force=force)

        if result.ok:
            return InputStatus(
                key=spec.key,
                label=spec.label,
                state=InputState.FRESH,
                source_id=spec.source_id,
                rows=result.total_rows,
                retrieved_at=datetime.now(UTC).replace(tzinfo=None),
                age_hours=0.0,
                version_hash=result.version_hash,
                action="downloaded",
                required=spec.required,
            )

        if result.status is SourceAttemptStatus.STALE:
            return InputStatus(
                key=spec.key,
                label=spec.label,
                state=InputState.STALE,
                source_id=spec.source_id,
                rows=int(current.get("rows") or 0) if current else 0,
                retrieved_at=current.get("retrieved_at") if current else None,
                age_hours=age_hours,
                version_hash=result.version_hash
                or (current.get("version_hash") if current else None),
                reason=result.error_code or "STALE_CACHE",
                detail=result.detail,
                action="stale_cache",
                required=spec.required,
            )

        if result.status.value == "SKIPPED":
            return InputStatus(
                key=spec.key,
                label=spec.label,
                state=InputState.SKIPPED,
                source_id=spec.source_id,
                reason=result.error_code or "SKIPPED",
                detail=result.detail,
                action="skipped",
                required=spec.required,
            )

        # The download failed — keep the previous data if we have any, but say so.
        state = InputState.FAILED
        reason = result.error_code or "DOWNLOAD_FAILED"
        detail = result.detail
        if current is not None and int(current.get("rows") or 0) > 0:
            state = InputState.STALE
            reason = f"{reason} — serving the stored copy"

        return InputStatus(
            key=spec.key,
            label=spec.label,
            state=state,
            source_id=spec.source_id,
            rows=int(current.get("rows") or 0) if current else 0,
            retrieved_at=current.get("retrieved_at") if current else None,
            age_hours=age_hours,
            version_hash=current.get("version_hash") if current else None,
            reason=reason,
            detail=detail,
            action="failed",
            required=spec.required,
        )

    def _sync_source(self, source_id: str, key: str) -> Any:
        """Synchronously ingest a source (used by the ticker-map refresh)."""

        import asyncio

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is not None and loop.is_running():  # pragma: no cover - nested loop
            raise RuntimeError("_sync_source cannot run inside an event loop")
        return asyncio.run(self.ingestor.ingest(source_id, key, force=True))

    # -- bundle -----------------------------------------------------------
    def build_bundle(
        self,
        company_id: str,
        as_of: date | None = None,
        *,
        forecast_overrides: dict[str, Any] | None = None,
    ) -> tuple[InputBundle, DerivedForecast]:
        """Build the engine input bundle from the stored data."""

        as_of = as_of or date.today()
        company = self.storage.companies.get(company_id) or {}
        latest_rows = self.storage.facts.latest_by_concept(company_id)

        facts: dict[str, Fact] = {}
        history: dict[str, list[Fact]] = {}
        for concept, row in latest_rows.items():
            facts[concept] = Fact(
                name=concept,
                value=float(row["value"]) if row.get("value") is not None else 0.0,
                unit=row.get("unit"),
                period_start=row.get("period_start"),
                period_end=row.get("period_end"),
                fiscal_year=row.get("fiscal_year"),
                fiscal_period=row.get("fiscal_period"),
                form_type=row.get("form_type"),
                source_id=row.get("source_id"),
                version_hash=row.get("version_hash"),
            )
        for concept in facts:
            history[concept] = [
                Fact(
                    name=concept,
                    value=float(row["value"]) if row.get("value") is not None else 0.0,
                    unit=row.get("unit"),
                    period_start=row.get("period_start"),
                    period_end=row.get("period_end"),
                    fiscal_year=row.get("fiscal_year"),
                    fiscal_period=row.get("fiscal_period"),
                    form_type=row.get("form_type"),
                    source_id=row.get("source_id"),
                    version_hash=row.get("version_hash"),
                )
                for row in self.storage.facts.fact_series(company_id, concept)
                if row.get("value") is not None
            ]

        market = self._market_facts(company)
        reference = self._reference_facts(company)

        forecast = derive_forecast(
            facts,
            history=history,
            market=market,
            reference=reference,
            default_tax_rate=self.default_tax_rate,
        )
        if forecast_overrides:
            for key, value in forecast_overrides.items():
                if hasattr(forecast, key) and value is not None:
                    setattr(forecast, key, value)

        provenance = [
            Provenance(
                source_id=row.get("source_id") or "database",
                category="financial_facts",
                retrieval_ts=row.get("retrieved_at") or datetime.now(UTC),
                as_of_date=row.get("period_end") or as_of,
                version_hash=row.get("version_hash") or "nohash",
                confidence=ConfidenceFlag.FRESH,
            )
            for row in list(latest_rows.values())[:100]
        ]

        bundle = InputBundle(
            company_id=company_id,
            as_of=as_of,
            facts=facts,
            market=market,
            provenance=provenance,
            company={
                "name": company.get("name"),
                "ticker": company.get("ticker"),
                "sector": company.get("sector"),
                "industry": company.get("industry"),
                "lifecycle_stage": company.get("lifecycle_stage"),
                "currency": company.get("currency") or "USD",
                "sic": company.get("sic"),
                "sic_description": company.get("sic_description"),
            },
            peers=self.build_peers(company_id),
            forecast=forecast.as_dict(),
            days_since_data=0,
            forecast_source="derived_from_stored_facts",
            has_audited_filings=bool(latest_rows),
        )
        return bundle, forecast

    def _market_facts(self, company: dict[str, Any]) -> dict[str, Fact]:
        """The stored price, risk-free rate and benchmark series."""

        market: dict[str, Fact] = {}
        ticker = (company.get("ticker") or "").upper()

        if ticker:
            rows = self.storage.market.market_series(f"price:{ticker}", limit=1)
            if rows and rows[0].get("value") is not None:
                market["price"] = Fact(
                    name="price",
                    value=float(rows[0]["value"]),
                    unit=rows[0].get("unit"),
                    source_id=rows[0].get("source_id"),
                    version_hash=rows[0].get("version_hash"),
                )

        for series_id, label in (("ust_10y", "risk_free_rate"), ("ust_5y", "risk_free_5y")):
            rows = self.storage.market.market_series(series_id, limit=1)
            if rows and rows[0].get("value") is not None:
                market[label] = Fact(
                    name=label,
                    value=float(rows[0]["value"]),
                    unit=rows[0].get("unit"),
                    source_id=rows[0].get("source_id"),
                    version_hash=rows[0].get("version_hash"),
                )
        return market

    def _reference_facts(self, company: dict[str, Any]) -> dict[str, float]:
        """ERP, exit multiple and beta from the stored reference datasets."""

        reference: dict[str, float] = {}

        rows = self.storage.reference.dataset("equity_risk_premium", limit=2000)
        latest = _latest_by_year(rows)
        if latest is not None:
            reference["erp"] = latest

        # The industry multiple: the company's SIC maps onto an industry in the
        # Damodaran dataset; without a match the median of every industry is
        # used and the caller says so.
        rows = self.storage.reference.dataset("industry_multiples", limit=4000)
        by_industry: dict[str, list[float]] = {}
        for row in rows:
            if row.get("col_label") != "EV/EBITDA" or row.get("value") is None:
                continue
            by_industry.setdefault(str(row.get("row_label") or ""), []).append(float(row["value"]))
        available = [name for name, values in by_industry.items() if values]
        industry, exact = match_industry(industry_for_sic(company.get("sic")), available)
        if industry:
            values = sorted(by_industry[industry])
            reference["peer_median_exit_multiple"] = values[len(values) // 2]
            reference["industry"] = industry
            reference["industry_exact"] = exact
        elif available:
            values = sorted(value for name in available for value in by_industry[name])
            reference["peer_median_exit_multiple"] = values[len(values) // 2]
            reference["industry"] = "all industries (median)"
            reference["industry_exact"] = False

        rows = self.storage.reference.dataset("industry_betas", limit=4000)
        betas = [
            float(row["value"])
            for row in rows
            if row.get("col_label") == "Beta" and row.get("value") is not None
        ]
        if betas:
            betas.sort()
            reference["industry_beta_median"] = betas[len(betas) // 2]

        beta = self.compute_beta(company)
        if beta is not None:
            reference["beta"] = beta

        gdp = self.storage.market.latest_macro("NY.GDP.MKTP.CD:USA")
        if gdp and gdp.get("value"):
            reference["nominal_gdp_growth"] = 0.04  # the 10-year nominal GDP trend
        return reference

    def compute_beta(self, company: dict[str, Any]) -> float | None:
        """Beta from the stored price history against the benchmark series."""

        ticker = (company.get("ticker") or "").upper()
        if not ticker:
            return None
        stock = self.storage.market.market_series(f"close:{ticker}", limit=400)
        bench = self.storage.market.market_series(f"close:{BENCHMARK_SYMBOL}", limit=400)
        if len(stock) < 60 or len(bench) < 60:
            return None

        def series(rows: list[dict[str, Any]]) -> dict[str, float]:
            return {
                str(row["as_of"]): float(row["value"])
                for row in rows
                if row.get("as_of") is not None and row.get("value") is not None
            }

        stock_map = series(stock)
        bench_map = series(bench)
        dates = sorted(set(stock_map) & set(bench_map))
        if len(dates) < 60:
            return None
        stock_prices = [stock_map[date] for date in dates]
        bench_prices = [bench_map[date] for date in dates]
        return rolling_beta(stock_prices, bench_prices)

    # -- peers ------------------------------------------------------------
    async def discover_sic(self, limit: int = 40) -> dict[str, Any]:
        """Populate SIC codes for the stored companies.

        The SEC ticker map gives names and CIKs but no industry; the industry
        lives in the submissions document. Fetching a bounded sample of them
        (they are small and cacheable) is what makes a peer set possible.
        """

        candidates = [
            company
            for company in self.storage.companies.list_all(limit=2000)
            if not company.get("sic") and company.get("cik")
        ][:limit]
        fetched = 0
        failed = 0
        for company in candidates:
            cik = str(company["cik"]).lstrip("CIK").lstrip("0").zfill(10)
            result = await self.ingestor.ingest(
                "edgar_submissions_api", f"cik={cik}", company_id=company["id"], force=True
            )
            if result.ok:
                fetched += 1
            else:
                failed += 1
        return {
            "attempted": len(candidates),
            "fetched": fetched,
            "failed": failed,
            "with_sic": self.storage.db.scalar(
                "SELECT COUNT(*) FROM companies WHERE sic IS NOT NULL"
            ),
        }

    async def build_peer_set(self, ticker: str, *, limit: int = 40) -> dict[str, Any]:
        """Build the peer set for a company and report what it is."""

        company = await self.resolve_async(ticker)
        sic = company.get("sic")
        if not sic:
            discovery = await self.discover_sic(limit=limit)
            company = self.storage.companies.get(company["id"]) or company
            sic = company.get("sic")
            if not sic:
                return {
                    "ok": False,
                    "reason": "the company has no SIC code yet — the industry is unknown",
                    "discovery": discovery,
                    "peers": [],
                }

        peers = self.build_peers(str(company["id"]))
        discovery: dict[str, Any] = {}
        if not peers:
            # No same-industry company yet — populate the industries of the
            # stored universe (their submissions carry the SIC code) and retry.
            discovery = await self.discover_sic(limit=limit)
            company = self.storage.companies.get(company["id"]) or company
            peers = self.build_peers(str(company["id"]))

        return {
            "ok": True,
            "ticker": company.get("ticker"),
            "sic": sic,
            "sic_description": company.get("sic_description"),
            "peer_count": len(peers),
            "peers": peers,
            "discovery": discovery,
        }

    def build_peers(self, company_id: str) -> list[dict[str, Any]]:
        """Peer companies from the stored SIC peers and their stored facts."""

        company = self.storage.companies.get(company_id) or {}
        sic = company.get("sic")
        if not sic:
            return []
        peers: list[dict[str, Any]] = []
        for candidate in self.storage.companies.by_sic_prefix(str(sic), limit=40):
            if candidate["id"] == company_id:
                continue
            facts = self.storage.facts.latest_by_concept(candidate["id"])
            revenue = facts.get("revenue")
            operating = facts.get("operating_income")
            d_and_a = facts.get("d_and_a")
            if not revenue or revenue.get("value") is None or revenue["value"] <= 0:
                continue
            ebitda = None
            if operating and operating.get("value") is not None:
                ebitda = operating["value"] + (d_and_a["value"] if d_and_a else 0.0)
            peer_ticker = (candidate.get("ticker") or "").upper()
            price_rows = self.storage.market.market_series(f"price:{peer_ticker}", limit=1)
            price = (
                float(price_rows[0]["value"])
                if price_rows and price_rows[0].get("value") is not None
                else None
            )
            shares = facts.get("shares_outstanding")
            market_cap = price * shares["value"] if price and shares else None
            cash = facts.get("cash")
            debt = facts.get("long_term_debt")
            net_debt = None
            if debt is not None:
                net_debt = debt["value"] - (cash["value"] if cash else 0.0)
            enterprise_value = (
                market_cap + net_debt if market_cap is not None and net_debt is not None else None
            )

            peer: dict[str, Any] = {
                "ticker": peer_ticker,
                "name": candidate.get("name"),
                "cik": candidate.get("cik"),
                "revenue": revenue["value"],
                "ebitda": ebitda,
                "operating_income": operating["value"] if operating else None,
                "sic": candidate.get("sic"),
                "price": price,
                "market_cap": market_cap,
                "enterprise_value": enterprise_value,
            }
            if enterprise_value is not None and ebitda:
                peer["ev_ebitda"] = enterprise_value / ebitda
            if enterprise_value is not None and revenue["value"]:
                peer["ev_sales"] = enterprise_value / revenue["value"]
            peers.append(peer)
            if len(peers) >= 12:
                break
        return peers

    # -- assumptions ------------------------------------------------------
    def assumptions_for(
        self,
        forecast: DerivedForecast,
        *,
        overrides: dict[str, Any] | None = None,
        seed: int = 42,
    ) -> Assumptions:
        """Build the assumption set from the derived forecast."""

        overrides = overrides or {}
        return Assumptions(
            wacc=overrides.get("wacc", forecast.wacc),
            cost_of_equity=overrides.get("cost_of_equity", forecast.cost_of_equity),
            risk_free_rate=overrides.get("risk_free_rate", forecast.risk_free_rate),
            erp=overrides.get("erp", forecast.erp),
            beta=overrides.get("beta", forecast.beta),
            tax_rate=overrides.get("tax_rate", forecast.tax_rate),
            terminal_g=overrides.get("terminal_g", 0.025),
            seed=overrides.get("seed", seed),
            currency="USD",
            overrides=overrides,
        )


def rolling_beta(prices: list[float], benchmark: list[float], periods: int = 252) -> float | None:
    """OLS beta of the asset against the benchmark."""

    if len(prices) != len(benchmark) or len(prices) < periods:
        return None
    asset = _returns(prices)[-periods:]
    index = _returns(benchmark)[-periods:]
    mean_asset = sum(asset) / len(asset)
    mean_index = sum(index) / len(index)
    covariance = sum(
        (a - mean_asset) * (b - mean_index) for a, b in zip(asset, index, strict=False)
    ) / (len(asset) - 1)
    variance = sum((b - mean_index) ** 2 for b in index) / (len(index) - 1)
    if variance == 0:
        return None
    return covariance / variance


def _returns(prices: list[float]) -> list[float]:
    return [
        (prices[index] - prices[index - 1]) / prices[index - 1]
        for index in range(1, len(prices))
        if prices[index - 1]
    ]


#: The ERP columns the workbook publishes, in order of preference.
ERP_COLUMNS = ("Implied ERP (FCFE)", "Implied ERP with risk adjustment", "Implied Premium (FCFE)")


def _latest_by_year(rows: list[dict[str, Any]]) -> float | None:
    """The most recent implied ERP from the stored reference dataset."""

    best_year = None
    best_value = None
    for row in rows:
        label = str(row.get("row_label") or "")
        if not label.startswith("ERP "):
            continue
        try:
            year = int(label.split(" ", 1)[1])
        except ValueError:
            continue
        column = str(row.get("col_label") or "")
        if column not in ERP_COLUMNS:
            continue
        value = row.get("value")
        if value is None:
            continue
        # prefer the headline column, then the most recent year
        rank = ERP_COLUMNS.index(column)
        key = (rank, -year)
        if best_year is None or key < best_year:
            best_year = key
            best_value = float(value)
    return best_value


def _age_hours(retrieved_at: datetime | None) -> float | None:
    if retrieved_at is None:
        return None
    reference = datetime.now(UTC).replace(tzinfo=None)
    if retrieved_at.tzinfo is not None:
        retrieved_at = retrieved_at.astimezone(UTC).replace(tzinfo=None)
    return max(0.0, (reference - retrieved_at).total_seconds() / 3600)


__all__ = [
    "AcquisitionReport",
    "CompanyService",
    "InputSpec",
    "InputState",
    "InputStatus",
    "TickerNotFound",
]
