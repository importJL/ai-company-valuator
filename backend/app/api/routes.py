"""REST + WebSocket surface (PRD A8).

| Method | Path                          | Purpose                                   |
|--------|-------------------------------|-------------------------------------------|
| POST   | /companies/resolve            | ticker/CIK/name → company + securities    |
| POST   | /data/hydrate                 | trigger the cascade for a category         |
| GET    | /data/provenance/{run_id}     | full source-attempt log                   |
| POST   | /valuations                   | run one or many methods → briefs          |
| POST   | /ensembles                    | consolidate briefs                        |
| GET    | /valuations/{run_id}/football-field | chart payload                       |
| POST   | /backtests                    | historical validation job                 |
| WS     | /runs/{run_id}/stream          | progress events                           |
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from app.data.demo import (
    DEMO_COMPANY,
    DEMO_FACTS,
    DEMO_FORECAST,
    DEMO_MARKET,
    DEMO_PEERS,
    demo_attempts,
    demo_provenance,
)
from app.data.registry import describe, get_registry
from app.engines.bridge import EquityBridge
from app.engines.inputs import Assumptions
from app.engines.registry import coverage
from app.ensemble.reconciler import RunContext, holistic_valuation
from app.schemas.run import (
    AssumptionSet,
    BacktestRequest,
    BacktestResult,
    EnsembleResult,
    FootballField,
    ValuationResponse,
)
from app.services.company_service import TickerNotFound
from app.services.valuation_service import ValuationService

logger = logging.getLogger("valor.api")

router = APIRouter()

#: Progress events are fanned out to the UI through this registry (A8 WS route).
_RUN_EVENTS: dict[str, asyncio.Queue] = {}


def _service() -> ValuationService:
    from app.main import state

    return state.service


def _storage():  # noqa: ANN202 - app.storage.repository.Storage | None
    from app.main import state

    return state.storage


def _ingestor():  # noqa: ANN202 - app.ingest.pipeline.Ingestor | None
    from app.main import state

    return state.ingestor


def _assumption_set_from_forecast(derived, overrides: dict[str, Any], base):  # noqa: ANN001, ANN202
    """Merge the user's overrides on top of the derived forecast."""

    payload = base.model_dump()
    for key in ("wacc", "cost_of_equity", "risk_free_rate", "beta", "tax_rate", "terminal_g"):
        if overrides.get(key) is not None:
            payload[key] = overrides[key]
        elif getattr(derived, key, None) is not None:
            payload[key] = getattr(derived, key)
    if overrides.get("seed") is not None:
        payload["seed"] = overrides["seed"]
    payload.setdefault("erp_vintage", None)
    return AssumptionSet(**{k: v for k, v in payload.items() if k in AssumptionSet.model_fields})


def _company_service():  # noqa: ANN202 - app.services.company_service.CompanyService | None
    from app.main import state

    return state.company_service


def _cache_stats() -> dict[str, Any]:
    from app.main import state

    if state.cache is None:
        return {}
    return state.cache.stats()


# --- request/response envelopes --------------------------------------------


class CompanyResolveRequest(BaseModel):
    query: str = Field(..., description="Ticker, CIK or company name.")
    as_of: date | None = None


class CompanyResolveResponse(BaseModel):
    company_id: str
    ticker: str | None = None
    cik: str | None = None
    name: str
    sector: str | None = None
    industry: str | None = None
    lifecycle_stage: str | None = None
    currency: str = "USD"
    securities: list[dict[str, Any]] = Field(default_factory=list)
    matched_by: str = "demo_fixture"


class SyncCompanyRequest(BaseModel):
    """Body of ``POST /companies/{ticker}/sync``."""

    as_of: date | None = None
    force: bool = Field(default=False, description="Re-download even when the data is fresh.")


class HydrateRequest(BaseModel):
    company_id: str
    category: str
    key: str
    run_id: str | None = None
    as_of: date | None = None


class HydrateResponse(BaseModel):
    category: str
    key: str
    value: Any = None
    stale: bool = False
    manual_required: bool = False
    provenance: dict[str, Any] | None = None
    attempts: list[dict[str, Any]] = Field(default_factory=list)


class ValuationRequest(BaseModel):
    company_id: str = "c_demo_0001"
    ticker: str | None = Field(
        default=None,
        description="A real ticker (e.g. AAPL). When given, the company's data is "
        "downloaded if it is missing or stale.",
    )
    force: bool = Field(
        default=False, description="Re-download even when the stored data is fresh."
    )
    as_of: date = Field(default_factory=date.today)
    methods: list[str] = Field(
        default_factory=lambda: [
            "dcf_enterprise",
            "rim",
            "trading_comps",
            "precedent_txns",
            "first_chicago",
            "replacement_cost",
        ]
    )
    assumptions: AssumptionSet = Field(default_factory=AssumptionSet)
    simulation: dict[str, Any] = Field(default_factory=dict)
    ensemble: dict[str, Any] = Field(default_factory=lambda: {"algorithm": "auto"})
    operator: str = "anonymous"

    model_config = {"protected_namespaces": ()}


class EnsembleRequest(BaseModel):
    briefs: list[dict[str, Any]] = Field(default_factory=list)
    run_id: str | None = None
    company_id: str = "c_demo_0001"
    as_of: date = Field(default_factory=date.today)
    assumptions: AssumptionSet = Field(default_factory=AssumptionSet)
    algorithm: str = "auto"


# --- companies --------------------------------------------------------------


@router.post("/companies/resolve", response_model=CompanyResolveResponse, tags=["companies"])
async def resolve_company(request: CompanyResolveRequest) -> CompanyResolveResponse:
    """Resolve a ticker/CIK/name to a company and its securities (PRD A8).

    The locally stored SEC ticker map answers first. A ticker that is not there
    triggers a refresh of that map (when it is stale), so a company VALOR has
    never seen can still be resolved.
    """

    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="query must not be empty")

    demo = DEMO_COMPANY
    is_demo = query.lower() in {
        str(demo["ticker"]).lower(),
        str(demo["cik"]),
        "demo",
        str(demo["name"]).lower(),
    }
    if is_demo:
        return CompanyResolveResponse(
            company_id=str(demo["company_id"]),
            ticker=str(demo["ticker"]),
            cik=str(demo["cik"]),
            name=str(demo["name"]),
            sector=str(demo["sector"]),
            industry=str(demo["industry"]),
            lifecycle_stage=str(demo["lifecycle_stage"]),
            currency=str(demo["currency"]),
            securities=[
                {
                    "class": "common",
                    "shares_out": 214_000_000,
                    "liquidation_pref": 0,
                    "conversion_terms": None,
                }
            ],
            matched_by="demo_fixture",
        )

    company_service = _company_service()
    storage = _storage()
    try:
        company = await company_service.resolve_async(query)
    except TickerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    securities = storage.companies.securities_for(company["id"]) if storage else []
    return CompanyResolveResponse(
        company_id=str(company["id"]),
        ticker=company.get("ticker"),
        cik=company.get("cik"),
        name=str(company.get("name") or company["id"]),
        sector=company.get("sector"),
        industry=company.get("industry"),
        lifecycle_stage=company.get("lifecycle_stage"),
        currency=company.get("currency") or "USD",
        securities=securities or [{"class": "common"}],
        matched_by="database",
    )


@router.post("/companies/{ticker}/sync", tags=["companies"])
async def sync_company(ticker: str, request: SyncCompanyRequest) -> dict[str, Any]:
    """Download whatever is missing or stale for a company.

    The response is the per-input acquisition report: every input with its status
    (``FRESH`` / ``STALE`` / ``MISSING`` / ``FAILED`` / ``SKIPPED``), the source,
    the age and — when something went wrong — the reason.
    """

    company_service = _company_service()
    try:
        company = await company_service.resolve_async(ticker)
    except TickerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    report = await company_service.ensure_data(
        ticker, request.as_of, force=request.force, company=company
    )
    return report.as_dict()


@router.post("/companies/{ticker}/peers", tags=["companies"])
async def build_peers(ticker: str, request: SyncCompanyRequest) -> dict[str, Any]:
    """Build the peer set for a company.

    The SEC ticker map has no industry code, so the industry's SIC code is
    fetched for a bounded sample of stored companies first; the peer set is then
    the same-industry companies whose facts are already stored.
    """

    company_service = _company_service()
    try:
        return await company_service.build_peer_set(ticker)
    except TickerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/companies/{ticker}/readiness", tags=["companies"])
async def company_readiness(ticker: str) -> dict[str, Any]:
    """What is stored for a company right now — without downloading anything."""

    company_service = _company_service()
    storage = _storage()
    try:
        company = await company_service.resolve_async(ticker)
    except TickerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    rows = storage.acquisitions.for_company(str(company["id"])) if storage else []
    facts = storage.facts.latest_by_concept(str(company["id"])) if storage else {}
    return {
        "ticker": company.get("ticker"),
        "company_id": company["id"],
        "company_name": company.get("name"),
        "acquisitions": rows,
        "facts": len(facts),
        "concepts": sorted(facts),
        "price": _latest_price(storage, company),
    }


def _latest_price(storage, company) -> float | None:  # noqa: ANN001, ANN202
    if storage is None:
        return None
    ticker = (company.get("ticker") or "").upper()
    rows = storage.market.market_series(f"price:{ticker}", limit=1)
    if rows and rows[0].get("value") is not None:
        return float(rows[0]["value"])
    return None


# --- data -------------------------------------------------------------------


@router.post("/data/hydrate", response_model=HydrateResponse, tags=["data"])
async def hydrate(request: HydrateRequest) -> HydrateResponse:
    """Trigger the cascade for one input category and return the provenance."""

    service = _service()
    resolved = await service.resolver.resolve(_resolution_request(request))
    return HydrateResponse(
        category=resolved.category,
        key=resolved.key,
        value=resolved.value,
        stale=resolved.stale,
        manual_required=resolved.manual_required,
        provenance=resolved.provenance.model_dump(mode="json"),
        attempts=[a.model_dump(mode="json") for a in resolved.attempts],
    )


def _resolution_request(request: HydrateRequest):  # noqa: ANN202 - local helper
    from app.data.cascade import ResolutionRequest

    return ResolutionRequest(
        category=request.category,
        key=request.key,
        run_id=request.run_id,
        as_of=request.as_of,
    )


@router.get("/data/provenance/{run_id}", tags=["data"])
async def provenance(run_id: str) -> dict[str, Any]:
    """Full source-attempt log for a run (PRD A8, FR-4.4)."""

    service = _service()
    attempts = service.run_store.audit_for(run_id)
    payload: list[dict[str, Any]] = []
    for record in attempts:
        payload.extend(record.payload.get("source_attempts", []))
    if not payload:
        payload = [a.model_dump(mode="json") for a in demo_attempts()]
    return {
        "run_id": run_id,
        "attempts": payload,
        "provenance": [p.model_dump(mode="json") for p in demo_provenance()],
        "dataset_version": "a91f3c7d20b45e18",
    }


@router.get("/sources", tags=["data"])
async def sources() -> dict[str, Any]:
    """The source registry as data (PRD FR-1.1) — the UI renders it as-is.

    Each entry carries its credential declaration and whether the credential is
    present in this environment, so the UI can say exactly what is missing.
    """

    from app.config import get_settings

    settings = get_settings()
    registry = get_registry()
    overrides = {"VALOR_EDGAR_USER_AGENT": settings.edgar_user_agent}
    rows = describe(registry, credential_overrides=overrides)

    storage = _storage()
    health = {}
    if storage is not None:
        for row in storage.attempts.health():
            health[row["source_id"]] = row

    for row in rows:
        metrics = health.get(row["id"])
        row["health"] = {
            "attempts": int(metrics.get("attempts") or 0) if metrics else 0,
            "success_rate": float(metrics.get("success_rate") or 0.0) if metrics else 0.0,
            "p95_latency_ms": metrics.get("p95_latency_ms") if metrics else None,
            "last_success_at": metrics.get("last_success_at") if metrics else None,
            "last_error": metrics.get("last_error") if metrics else None,
            "staleness_days": metrics.get("staleness_days") if metrics else None,
        }

    return {
        "registry_version": registry.registry_version,
        "categories": registry.categories(),
        "sources": rows,
    }


@router.get("/sources/health", tags=["data"])
async def source_health() -> dict[str, Any]:
    """Per-source success rate, p95 latency and staleness (PRD FR-5.1)."""

    storage = _storage()
    if storage is None:
        return {"sources": []}
    return {"sources": storage.attempts.health()}


class SyncRequest(BaseModel):
    """Body of ``POST /sources/{source_id}/sync``."""

    key: str = ""
    company_id: str | None = None
    force: bool = Field(default=False, description="Ignore the cache and refetch.")


@router.post("/sources/{source_id}/sync", tags=["data"])
async def sync_source(source_id: str, request: SyncRequest) -> dict[str, Any]:
    """Fetch one registered source live and store the result."""

    ingestor = _ingestor()
    if ingestor is None:
        raise HTTPException(status_code=503, detail="the ingestion pipeline is not available")
    result = await ingestor.ingest(
        source_id,
        request.key,
        company_id=request.company_id,
        force=request.force,
    )
    return result.as_dict()


class BatchSyncRequest(BaseModel):
    """Body of ``POST /sources/sync`` — several sources in one call."""

    jobs: list[dict[str, str]] = Field(
        default_factory=list, description='[{"source_id": "…", "key": "…"}]'
    )
    company_id: str | None = None
    force: bool = False


@router.post("/sources/sync", tags=["data"])
async def sync_sources(request: BatchSyncRequest) -> dict[str, Any]:
    """Fetch several registered sources in one call."""

    ingestor = _ingestor()
    if ingestor is None:
        raise HTTPException(status_code=503, detail="the ingestion pipeline is not available")
    jobs = [(job["source_id"], job.get("key", "")) for job in request.jobs]
    results = await ingestor.ingest_many(jobs, company_id=request.company_id, force=request.force)
    return {
        "results": [result.as_dict() for result in results],
        "total_rows": sum(result.total_rows for result in results),
    }


@router.get("/data/stats", tags=["data"])
async def data_stats() -> dict[str, Any]:
    """Row counts per table — the local database at a glance."""

    storage = _storage()
    if storage is None:
        raise HTTPException(status_code=503, detail="the database is not available")
    stats = storage.stats()
    stats["cache"] = _cache_stats()
    return stats


@router.get("/data/companies", tags=["data"])
async def list_companies(limit: int = 50, q: str | None = None) -> dict[str, Any]:
    """The companies stored locally — searchable by name or ticker."""

    storage = _storage()
    if storage is None:
        raise HTTPException(status_code=503, detail="the database is not available")
    rows = storage.companies.search(q, limit) if q else storage.companies.list_all(limit)
    return {"companies": rows, "count": len(rows)}


@router.get("/data/companies/{company_id}", tags=["data"])
async def get_company(company_id: str) -> dict[str, Any]:
    """One company with its securities, latest facts and market inputs."""

    storage = _storage()
    if storage is None:
        raise HTTPException(status_code=503, detail="the database is not available")
    company = storage.companies.get(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail=f"company '{company_id}' not found")
    return {
        "company": company,
        "securities": storage.companies.securities_for(company_id),
        "facts": storage.facts.latest_by_concept(company_id),
        "concepts": storage.facts.concepts(company_id),
    }


@router.get("/data/series/{series_id}", tags=["data"])
async def get_series(series_id: str, limit: int = 365) -> dict[str, Any]:
    """A stored market-input or macro series."""

    storage = _storage()
    if storage is None:
        raise HTTPException(status_code=503, detail="the database is not available")
    market = storage.market.market_series(series_id, limit)
    macro = storage.market.macro_series(series_id, limit)
    return {"series_id": series_id, "market_inputs": market, "macro_series": macro}


@router.get("/data/reference/{dataset}", tags=["data"])
async def get_reference(dataset: str, limit: int = 200) -> dict[str, Any]:
    """Rows of a stored reference dataset (ERP, industry betas, ESG…)."""

    storage = _storage()
    if storage is None:
        raise HTTPException(status_code=503, detail="the database is not available")
    return {
        "dataset": dataset,
        "rows": storage.reference.dataset(dataset, limit),
        "datasets": storage.reference.datasets(),
    }


@router.get("/datasets", tags=["data"])
async def list_datasets() -> dict[str, Any]:
    """The cold-tier artefact registry — the bulk downloads on disk."""

    storage = _storage()
    if storage is None:
        raise HTTPException(status_code=503, detail="the database is not available")
    return {"datasets": storage.datasets.list()}


@router.get("/data/cache", tags=["data"])
async def list_cache(source_id: str | None = None, limit: int = 100) -> dict[str, Any]:
    """The persistent cache entries, newest first."""

    storage = _storage()
    if storage is None:
        raise HTTPException(status_code=503, detail="the database is not available")
    return {"entries": storage.cache.list(limit, source_id), "stats": _cache_stats()}


@router.get("/methods", tags=["methods"])
async def methods() -> dict[str, Any]:
    """Method-coverage matrix (PRD A3) with implementation status."""

    return {"methods": coverage()}


# --- valuations -------------------------------------------------------------


@router.post("/valuations", response_model=ValuationResponse, tags=["valuations"])
async def run_valuation(request: ValuationRequest) -> ValuationResponse:
    """Run one or many methods and return the briefs (PRD A8)."""

    service = _service()
    company_service = _company_service()
    forecast = dict(DEMO_FORECAST)
    if request.simulation:
        forecast.update(request.simulation)

    acquisition: dict[str, Any] | None = None
    derived_forecast: dict[str, Any] | None = None
    assumption_set = request.assumptions

    ticker = (request.ticker or "").strip().upper()
    if not ticker and request.company_id and not request.company_id.startswith("c_"):
        # A bare identifier that is not a demo id is treated as a ticker.
        ticker = request.company_id.upper()

    if ticker and company_service is not None:
        # ---- a real company: make sure the data is there, then calculate ----
        try:
            company_row = await company_service.resolve_async(ticker)
        except TickerNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        report = await company_service.ensure_data(
            ticker, request.as_of, force=request.force, company=company_row
        )
        acquisition = report.as_dict()

        bundle, derived = company_service.build_bundle(str(company_row["id"]), request.as_of)
        derived_forecast = derived.as_dict()

        overrides = request.assumptions.model_dump(exclude_none=True)
        assumption_set = _assumption_set_from_forecast(derived, overrides, request.assumptions)

        company = dict(bundle.company)
        facts = {name: fact.value for name, fact in bundle.facts.items()}
        market = {name: fact.value for name, fact in bundle.market.items()}
        provenance_items = list(bundle.provenance)
        peers = list(bundle.peers)
        forecast = dict(bundle.forecast)
        attempts = demo_attempts()
        company_id = str(company_row["id"])
    else:
        # ---- the demo fixture, so the UI is never empty on a fresh checkout ----
        bundle = service.bundle_from_database(request.company_id, request.as_of, forecast=forecast)
        if bundle is not None:
            company = dict(bundle.company)
            facts = {name: fact.value for name, fact in bundle.facts.items()}
            market = {name: fact.value for name, fact in bundle.market.items()}
            provenance_items = list(bundle.provenance)
            attempts = demo_attempts()
            peers = list(bundle.peers)
            forecast = {**forecast, "fcff_growth": 0.05, "forecast_source": "none"}
        else:
            company = dict(DEMO_COMPANY)
            facts = dict(DEMO_FACTS)
            market = dict(DEMO_MARKET)
            provenance_items = demo_provenance()
            attempts = demo_attempts()
            peers = list(DEMO_PEERS)
        company_id = request.company_id

    run, briefs, result, provenance_items, attempts = await service.run_valuation(
        company_id=company_id,
        as_of=request.as_of,
        methods=request.methods,
        assumptions=assumption_set,
        operator=request.operator,
        seed=request.assumptions.seed or 42,
        algorithm=str(request.ensemble.get("algorithm", "auto")),
        company=company,
        facts=facts,
        market=market,
        peers=peers,
        forecast=forecast,
        provenance=provenance_items,
        attempts=attempts,
    )

    football = service.football_field(run.id, briefs, result)

    return ValuationResponse(
        run=run,
        briefs=briefs,
        ensemble=result.to_result() if result else None,
        provenance=provenance_items,
        attempts=attempts,
        football_field=football,
        details=service.run_store.details.get(run.id, {}),
        peers=service.run_store.peers.get(run.id, []),
        acquisition=acquisition,
        forecast=derived_forecast,
    )


@router.post("/ensembles", response_model=EnsembleResult, tags=["ensembles"])
async def run_ensemble(request: EnsembleRequest) -> EnsembleResult:
    """Consolidate briefs into a distribution and a point estimate (PRD FR-3)."""

    from app.schemas.brief import ValuationBrief

    briefs: list[ValuationBrief] = []
    for payload in request.briefs:
        try:
            briefs.append(ValuationBrief.model_validate(payload))
        except Exception as exc:  # noqa: BLE001 - report the offending brief
            raise HTTPException(status_code=422, detail=f"invalid brief: {exc}") from exc

    assumptions = Assumptions(
        wacc=request.assumptions.wacc,
        cost_of_equity=request.assumptions.cost_of_equity,
        risk_free_rate=request.assumptions.risk_free_rate,
        beta=request.assumptions.beta,
        tax_rate=request.assumptions.tax_rate if request.assumptions.tax_rate is not None else 0.21,
        terminal_g=(
            request.assumptions.terminal_g if request.assumptions.terminal_g is not None else 0.025
        ),
        seed=request.assumptions.seed or 42,
    )

    from app.engines.inputs import Fact, InputBundle

    bundle = InputBundle(
        company_id=request.company_id,
        as_of=request.as_of,
        company=dict(DEMO_COMPANY),
        facts={name: Fact(name=name, value=float(value)) for name, value in DEMO_FACTS.items()},
        market={name: Fact(name=name, value=float(value)) for name, value in DEMO_MARKET.items()},
        peers=list(DEMO_PEERS),
        forecast=dict(DEMO_FORECAST),
        provenance=demo_provenance(),
        days_since_data=int(DEMO_FORECAST.get("days_since_data", 0)),
        forecast_source=str(DEMO_FORECAST.get("forecast_source", "none")),
        has_audited_filings=bool(DEMO_FORECAST.get("has_audited_filings")),
        has_unaudited=bool(DEMO_FORECAST.get("has_unaudited")),
    )

    bridge = EquityBridge.from_bundle(bundle, assumptions)
    result = holistic_valuation(
        bundle=bundle,
        assumptions=assumptions,
        briefs=briefs,
        bridge=bridge,
        context=RunContext(
            has_audited_filings=bundle.has_audited_filings,
            has_unaudited=bundle.has_unaudited,
            forecast_source=bundle.forecast_source,
            peer_count=len(bundle.peers),
            days_since_data=bundle.days_since_data,
            n_labeled=int(DEMO_FORECAST.get("n_labeled", 0)),
            nominal_gdp_growth=DEMO_FORECAST.get("nominal_gdp_growth"),
            peer_median_exit_multiple=DEMO_FORECAST.get("peer_median_exit_multiple"),
        ),
        algorithm=request.algorithm,
    )
    return result.to_result()


@router.get(
    "/valuations/{run_id}/football-field", response_model=FootballField, tags=["valuations"]
)
async def football_field(run_id: str) -> FootballField:
    """Chart payload for the football field (PRD FR-3.4)."""

    service = _service()
    run = service.run_store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"run '{run_id}' not found")
    return FootballField(
        run_id=run_id,
        entries=[],
        consolidated={},
        per_share={},
    )


@router.get("/runs/{run_id}", tags=["valuations"])
async def get_run(run_id: str) -> dict[str, Any]:
    """The immutable run record (PRD FR-4.4)."""

    service = _service()
    run = service.run_store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"run '{run_id}' not found")
    audit = [r.to_dict() for r in service.run_store.audit_for(run_id)]
    return {"run": run, "audit": audit}


@router.get("/runs", tags=["valuations"])
async def list_runs(limit: int = 50) -> dict[str, Any]:
    service = _service()
    return {"runs": service.run_store.list_runs(limit=limit)}


# --- backtests --------------------------------------------------------------


@router.post("/backtests", response_model=BacktestResult, tags=["backtests"])
async def backtest(request: BacktestRequest) -> BacktestResult:
    """Historical validation job (PRD A8, FR-5.3)."""

    from app.backtest.metrics import evaluate

    result = evaluate(
        methods=request.methods,
        algorithm=request.ensemble_algorithm,
        min_coverage=request.min_coverage,
        max_coverage=request.max_coverage,
    )
    return result


# --- progress stream --------------------------------------------------------


@router.websocket("/runs/{run_id}/stream")
async def stream_run(websocket: WebSocket, run_id: str) -> None:
    """Progress events for a running valuation (PRD A8)."""

    await websocket.accept()
    queue = _RUN_EVENTS.setdefault(run_id, asyncio.Queue())
    try:
        await websocket.send_json(
            json.dumps(
                {
                    "type": "connected",
                    "run_id": run_id,
                    "message": "stream opened",
                }
            )
        )
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15.0)
            except TimeoutError:
                await websocket.send_json(json.dumps({"type": "heartbeat", "run_id": run_id}))
                continue
            await websocket.send_json(json.dumps(event, default=str))
    except WebSocketDisconnect:
        logger.info("websocket disconnected for run %s", run_id)
    finally:
        _RUN_EVENTS.pop(run_id, None)


async def publish_progress(run_id: str, event: dict[str, Any]) -> None:
    """Publish a progress event to the run stream (used by the worker)."""

    queue = _RUN_EVENTS.get(run_id)
    if queue is not None:
        await queue.put({"run_id": run_id, **event})
