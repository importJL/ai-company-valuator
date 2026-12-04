"""FastAPI application factory (PRD A6).

``uvicorn app.main:app --reload`` runs the API on :8000.

The application owns three long-lived singletons:

* the **local database** (DuckDB) — the PRD's A7 tables plus the persistent
  hot/warm/cold cache;
* the **valuation service** — the cascade, the engines and the reconciler;
* the **ingestor** — the operational path that fetches a registered source and
  stores it.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.config import get_settings
from app.data.cache import CacheManager
from app.data.cascade import CascadeResolver
from app.data.enrichment import EnrichmentQueue
from app.data.ratelimit import RateLimitGovernor
from app.data.registry import get_registry
from app.ingest.pipeline import Ingestor
from app.schemas.provenance import TtlClass
from app.services.company_service import CompanyService
from app.services.valuation_service import ValuationService
from app.storage.cache_store import DatabaseTier
from app.storage.database import Database
from app.storage.repository import Storage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("valor")


@dataclass
class AppState:
    """Long-lived singletons wired at startup."""

    service: ValuationService
    company_service: CompanyService | None = None
    storage: Storage | None = None
    db: Database | None = None
    ingestor: Ingestor | None = None
    cache: CacheManager | None = None
    extras: dict[str, Any] = field(default_factory=dict)


def _build_state() -> AppState:
    """Create the database, the cache tiers, the service and the ingestor."""

    settings = get_settings()
    db = Database(settings.duckdb_path).connect()
    db.ensure_schema()
    storage = Storage(db)

    cache = CacheManager(
        hot=DatabaseTier(storage.cache, TtlClass.HOT),
        warm=DatabaseTier(storage.cache, TtlClass.WARM),
        cold=DatabaseTier(storage.cache, TtlClass.COLD),
    )

    registry = get_registry()
    resolver = CascadeResolver(
        registry=registry,
        cache=cache,
        governor=RateLimitGovernor(),
        enrichment=EnrichmentQueue(),
    )
    service = ValuationService(registry=registry, resolver=resolver, storage=storage)
    ingestor = Ingestor(
        registry=registry,
        storage=storage,
        cache=cache,
        governor=RateLimitGovernor(),
        user_agent=settings.edgar_user_agent,
        data_dir=settings.data_dir,
    )
    company_service = CompanyService(storage=storage, ingestor=ingestor, registry=registry)
    return AppState(
        service=service,
        company_service=company_service,
        storage=storage,
        db=db,
        ingestor=ingestor,
        cache=cache,
    )


state = AppState(service=ValuationService())


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201 - FastAPI signature
    settings = get_settings()
    global state  # noqa: PLW0603 - the app owns one state object
    state = _build_state()
    logger.info(
        "VALOR %s starting (registry=%s, database=%s)",
        settings.version,
        settings.registry_path,
        settings.duckdb_path,
    )
    try:
        yield
    finally:
        if state.db is not None:
            state.db.close()
        logger.info("VALOR shutting down")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="VALOR — Valuation Analytics & Reconciliation Engine",
        version=settings.version,
        description=(
            "Data acquisition (cascading, cached, provenanced), calculation "
            "(pure engines) and consolidation (ensemble reconciler)."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # noqa: ANN001, ANN202
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - started) * 1000
        response.headers["x-request-id"] = request_id
        response.headers["x-duration-ms"] = f"{duration_ms:.1f}"
        logger.info(
            "%s %s -> %s (%.1f ms) request_id=%s",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            request_id,
        )
        return response

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": str(exc)})

    app.include_router(router, prefix="")

    @app.get("/healthz", tags=["ops"])
    async def healthz() -> dict[str, object]:
        return {
            "status": "ok",
            "version": settings.version,
            "database": str(state.db.path) if state.db else None,
        }

    @app.get("/readyz", tags=["ops"])
    async def readyz() -> dict[str, object]:
        storage = state.storage
        return {
            "status": "ready",
            "registry": settings.registry_path,
            "database": str(state.db.path) if state.db else None,
            "persistent_store": settings.has_persistent_store,
            "tables": storage.stats()["tables"] if storage else {},
        }

    return app


app = create_app()
