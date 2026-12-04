"""Ingestion pipeline — fetch a registered source, store it, and prove it worked.

This is the operational half of PRD FR-1: the **cascade** answers "what is the
value of this input right now", the **ingestor** answers "go and get the data,
put it in the database, and record what happened". They share the registry, the
rate-limit governor and the extractors, so a source behaves identically whether
it is fetched on the hot path or by the nightly job.

Every ingest:

1. checks the source's credential declaration (FR-1.6, and NFR-4 — secrets come
   from the process environment or the local ``.env`` file);
2. serves a fresh cache entry instead of hitting the network (FR-1.3);
3. respects the source's rate limit (FR-1.6);
4. normalises the payload into the PRD's A7 tables;
5. writes the rows and the cache entry;
6. records a ``source_attempts`` row, which is what the Source Health frame and
   the FR-5.1 metrics read.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import get_env_value
from app.data.cache import CacheManager
from app.data.extractor import ExtractOutcome, HttpExtractor, SourceExtractor
from app.data.extractors import build_extractor
from app.data.extractors.normalizers import default_context, normalize
from app.data.provenance import build_provenance
from app.data.ratelimit import RateLimitGovernor
from app.data.registry import Registry, SourceSpec
from app.schemas.provenance import (
    AccessMethod,
    ConfidenceFlag,
    Provenance,
    SourceAttemptStatus,
    TtlClass,
)
from app.storage.repository import Storage

logger = logging.getLogger("valor.ingest")
MAX_RATE_LIMIT_RETRY_WAIT_SECONDS = 60.0


@dataclass
class IngestResult:
    """What one ingest did."""

    source_id: str
    category: str = ""
    status: SourceAttemptStatus = SourceAttemptStatus.SUCCESS
    rows: dict[str, int] = field(default_factory=dict)
    total_rows: int = 0
    latency_ms: float = 0.0
    detail: str | None = None
    error_code: str | None = None
    version_hash: str | None = None
    confidence: ConfidenceFlag = ConfidenceFlag.FRESH
    cache_key: str | None = None
    from_cache: bool = False
    dataset: dict[str, Any] | None = None
    provenance: Provenance | None = None

    @property
    def ok(self) -> bool:
        return self.status in (SourceAttemptStatus.SUCCESS,)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "category": self.category,
            "status": self.status.value,
            "rows": self.rows,
            "total_rows": self.total_rows,
            "latency_ms": round(self.latency_ms, 1),
            "detail": self.detail,
            "error_code": self.error_code,
            "version_hash": self.version_hash,
            "confidence": self.confidence.value,
            "cache_key": self.cache_key,
            "from_cache": self.from_cache,
            "dataset": self.dataset,
        }


class Ingestor:
    """Fetches registered sources and persists them."""

    def __init__(
        self,
        registry: Registry,
        storage: Storage,
        *,
        cache: CacheManager | None = None,
        governor: RateLimitGovernor | None = None,
        extractors: dict[str, SourceExtractor] | None = None,
        user_agent: str = "VALOR/0.1 (research@example.com)",
        data_dir: str | Path | None = None,
        max_bulk_bytes: int = 2 * 1024 * 1024 * 1024,  # the SEC archive is ~1.5 GB
    ) -> None:
        self.registry = registry
        self.storage = storage
        self.cache = cache or CacheManager()
        self.governor = governor or RateLimitGovernor()
        self.extractors = extractors if extractors is not None else {}
        self.user_agent = user_agent
        self.data_dir = Path(data_dir) if data_dir else Path("var/data")
        self.max_bulk_bytes = max_bulk_bytes

    # -- public API ------------------------------------------------------
    async def ingest(
        self,
        source_id: str,
        key: str,
        *,
        company_id: str | None = None,
        run_id: str | None = None,
        force: bool = False,
    ) -> IngestResult:
        """Fetch one source for one key and store the result."""

        source = self.registry.by_id(source_id)
        if source is None:
            return IngestResult(
                source_id=source_id,
                status=SourceAttemptStatus.ERROR,
                error_code="UNKNOWN_SOURCE",
                detail=f"source '{source_id}' is not in the registry",
            )

        if source.access_method in (AccessMethod.MANUAL_QUEUE, AccessMethod.PAID_RESERVED):
            reason = (
                "manual enrichment queue — a reviewer must supply the value"
                if source.access_method == AccessMethod.MANUAL_QUEUE
                else "reserved interface — not contacted in v1"
            )
            self._record_attempt(
                source, run_id, SourceAttemptStatus.SKIPPED, 0.0, "RESERVED", reason
            )
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=SourceAttemptStatus.SKIPPED,
                error_code="RESERVED",
                detail=reason,
            )

        cache_key = f"{source.id}:{key}"

        if not force:
            cached = self.cache.get(cache_key, source.ttl_class)
            if cached is not None and cached.is_fresh():
                self._record_attempt(
                    source,
                    run_id,
                    SourceAttemptStatus.SUCCESS,
                    0.0,
                    None,
                    "cache hit",
                    version_hash=(cached.metadata or {}).get("version_hash"),
                    confidence=ConfidenceFlag.CACHED,
                )
                return IngestResult(
                    source_id=source_id,
                    category=source.category,
                    status=SourceAttemptStatus.SUCCESS,
                    detail="served from cache",
                    confidence=ConfidenceFlag.CACHED,
                    cache_key=cache_key,
                    from_cache=True,
                    version_hash=(cached.metadata or {}).get("version_hash"),
                )

        # The credential policy is checked first: it is a configuration question,
        # not a network one, and it must be visible even when no extractor is
        # bound to the source.
        missing = _missing_credential(source)
        if missing:
            self._record_attempt(
                source,
                run_id,
                SourceAttemptStatus.ERROR,
                0.0,
                "CREDENTIAL_MISSING",
                missing,
            )
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=SourceAttemptStatus.ERROR,
                error_code="CREDENTIAL_MISSING",
                detail=missing,
            )

        extractor = self._extractor_for(source)
        if extractor is None:
            self._record_attempt(
                source,
                run_id,
                SourceAttemptStatus.ERROR,
                0.0,
                "NO_EXTRACTOR",
                f"no extractor registered for parser '{source.parser}'",
            )
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=SourceAttemptStatus.ERROR,
                error_code="NO_EXTRACTOR",
                detail=f"no extractor registered for parser '{source.parser}'",
            )

        outcome = await self._extract_once(source, extractor, key)
        outcome = await self._retry(source, extractor, key, outcome)

        if not outcome.ok:
            self._record_attempt(
                source,
                run_id,
                outcome.status,
                outcome.latency_ms,
                outcome.error_code,
                outcome.detail,
                http_status=outcome.http_status,
                retries=outcome.retries,
            )
            stale = self.cache.get_stale(cache_key)
            if stale is not None:
                logger.warning(
                    "%s failed (%s); serving stale cache for %s",
                    source.id,
                    outcome.error_code or outcome.status.value,
                    cache_key,
                )
                return IngestResult(
                    source_id=source_id,
                    category=source.category,
                    status=SourceAttemptStatus.STALE,
                    detail=f"{outcome.detail or outcome.status.value}; serving stale cached data",
                    error_code=outcome.error_code,
                    version_hash=(stale.metadata or {}).get("version_hash"),
                    confidence=ConfidenceFlag.STALE,
                    cache_key=cache_key,
                    from_cache=True,
                )
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=outcome.status,
                latency_ms=outcome.latency_ms,
                error_code=outcome.error_code,
                detail=outcome.detail,
                cache_key=cache_key,
            )

        return self._persist(source, outcome, key, cache_key, company_id, run_id)

    async def ingest_many(
        self, jobs: list[tuple[str, str]], *, company_id: str | None = None, force: bool = False
    ) -> list[IngestResult]:
        """Run several ingests, respecting each source's own rate limit."""

        results: list[IngestResult] = []
        for source_id, key in jobs:
            results.append(await self.ingest(source_id, key, company_id=company_id, force=force))
        return results

    async def ingest_bulk(
        self, source_id: str, *, run_id: str | None = None, max_bytes: int | None = None
    ) -> IngestResult:
        """Stream a bulk archive to disk and register the artefact (FR-1.4)."""

        source = self.registry.by_id(source_id)
        if source is None:
            return IngestResult(
                source_id=source_id,
                status=SourceAttemptStatus.ERROR,
                error_code="UNKNOWN_SOURCE",
            )
        if source.access_method != AccessMethod.BULK_ZIP:
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=SourceAttemptStatus.ERROR,
                error_code="NOT_BULK",
                detail=f"'{source_id}' is not a bulk_zip source",
            )

        extractor = self._extractor_for(source)
        if not isinstance(extractor, HttpExtractor):
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=SourceAttemptStatus.ERROR,
                error_code="NO_EXTRACTOR",
            )

        target = self.data_dir / source.id / f"{source.id}.zip"
        started = datetime.now(UTC)
        try:
            status, path, written = await extractor.fetch_to_file(
                source.endpoint,
                target,
                headers=extractor.credential_headers(source),
                params=extractor.credential_params(source),
                max_bytes=max_bytes or self.max_bulk_bytes,
            )
        except Exception as exc:  # noqa: BLE001 - network/IO failure
            target.unlink(missing_ok=True)  # a partial download is not an artefact
            self._record_attempt(
                source, run_id, SourceAttemptStatus.ERROR, 0.0, "BULK_FAILED", str(exc)
            )
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=SourceAttemptStatus.ERROR,
                error_code="BULK_FAILED",
                detail=str(exc),
            )

        latency_ms = (datetime.now(UTC) - started).total_seconds() * 1000
        if status >= 400:
            self._record_attempt(
                source,
                run_id,
                SourceAttemptStatus.ERROR,
                latency_ms,
                f"HTTP_{status}",
                f"bulk download returned HTTP {status}",
                http_status=status,
            )
            return IngestResult(
                source_id=source_id,
                category=source.category,
                status=SourceAttemptStatus.ERROR,
                error_code=f"HTTP_{status}",
                latency_ms=latency_ms,
            )

        content_hash = _file_hash(path)
        dataset = {
            "source_id": source.id,
            "dataset": source.category,
            "content_hash": content_hash,
            "bytes": written,
            "storage_path": str(path),
            "format": "zip",
            "notes": f"streamed bulk artefact for {source.id}",
        }
        self.storage.datasets.record(dataset)
        self._record_attempt(
            source,
            run_id,
            SourceAttemptStatus.SUCCESS,
            latency_ms,
            None,
            f"streamed {written} bytes to {path}",
            version_hash=content_hash,
        )
        return IngestResult(
            source_id=source_id,
            category=source.category,
            status=SourceAttemptStatus.SUCCESS,
            latency_ms=latency_ms,
            version_hash=content_hash,
            dataset=dataset,
            detail=f"streamed {written} bytes to {path}",
        )

    async def _retry(
        self,
        source: SourceSpec,
        extractor: SourceExtractor,
        key: str,
        outcome: ExtractOutcome,
        attempts: int = 2,
    ) -> ExtractOutcome:
        """Retry transient failures, spacing every attempt through the governor."""

        rate_limit_retries = 0
        for attempt in range(attempts):
            if outcome.status is SourceAttemptStatus.RATE_LIMITED:
                if rate_limit_retries >= 1:
                    break
                rate_limit_retries += 1
                if outcome.retry_after_seconds is not None:
                    delay = outcome.retry_after_seconds
                    if delay > MAX_RATE_LIMIT_RETRY_WAIT_SECONDS:
                        break
                else:
                    delay = max(
                        5.0, RateLimitGovernor.backoff_delay(attempt, base=10.0, cap=60.0)
                    )
            elif outcome.status is SourceAttemptStatus.TIMEOUT:
                delay = min(30.0, 0.5 * (2**attempt))
            elif outcome.status is SourceAttemptStatus.ERROR and outcome.error_code == "NETWORK":
                delay = min(30.0, 0.5 * (2**attempt))
            else:
                break
            logger.info("%s returned %s; retrying in %.1fs", source.id, outcome.status.value, delay)
            if delay:
                await asyncio.sleep(delay)
            outcome = await self._extract_once(source, extractor, key)
            outcome.retries = attempt + 1
        return outcome

    async def _extract_once(
        self, source: SourceSpec, extractor: SourceExtractor, key: str
    ) -> ExtractOutcome:
        if isinstance(extractor, HttpExtractor):
            return await extractor.extract(source, key)
        await self._acquire_request_slot(source)
        return await extractor.extract(source, key)

    async def _acquire_request_slot(self, source: SourceSpec) -> None:
        await self.governor.acquire(
            source.id, source.rate_limit.requests, source.rate_limit.per_seconds
        )

    # -- internals -------------------------------------------------------
    def _extractor_for(self, source: SourceSpec) -> SourceExtractor | None:
        extractor = self.extractors.get(source.id)
        if extractor is None:
            extractor = build_extractor(
                source.parser,
                user_agent=self.user_agent,
                credential_values={"VALOR_EDGAR_USER_AGENT": self.user_agent},
            )
        if extractor is None:
            return None
        if isinstance(extractor, HttpExtractor):
            extractor.set_request_limiter(self._acquire_request_slot)
        self.extractors[source.id] = extractor
        return extractor

    def _persist(
        self,
        source: SourceSpec,
        outcome: ExtractOutcome,
        key: str,
        cache_key: str,
        company_id: str | None,
        run_id: str | None,
    ) -> IngestResult:
        payload = outcome.value
        version_hash = Provenance.version_hash_of(payload)
        retrieved_at = datetime.now(UTC).replace(tzinfo=None)
        as_of = outcome.as_of_date or retrieved_at.date()

        provenance = build_provenance(
            source,
            as_of_date=as_of,
            payload=payload,
            confidence=ConfidenceFlag.FRESH,
            retrieval_ts=datetime.now(UTC),
            url=source.endpoint,
        )

        resolved_company = company_id or _company_id_from_key(key)
        ctx = default_context(
            source.id,
            version_hash,
            key=key,
            company_id=resolved_company,
            as_of=as_of,
            retrieved_at=retrieved_at,
            ttl_class=source.ttl_class.value,
        )

        batch = normalize(source.parser, payload, ctx)

        rows: dict[str, int] = {}
        if batch.companies:
            rows["companies"] = len(batch.companies)
            for company in batch.companies:
                stored_id = self.storage.companies.upsert_company(company)
                if resolved_company is None and stored_id:
                    resolved_company = stored_id
                    ctx["company_id"] = stored_id
        if batch.securities:
            rows["securities"] = len(batch.securities)
            for security in batch.securities:
                security.setdefault("company_id", resolved_company)
                self.storage.companies.upsert_security(security)
        if batch.facts:
            for fact in batch.facts:
                fact.setdefault("company_id", resolved_company)
                fact.setdefault("source_id", source.id)
                fact.setdefault("version_hash", version_hash)
            rows["financial_facts"] = self.storage.facts.upsert_many(batch.facts)
        if batch.market_inputs:
            for item in batch.market_inputs:
                item.setdefault("source_id", source.id)
                item.setdefault("version_hash", version_hash)
                item.setdefault("retrieved_at", retrieved_at)
                item.setdefault("ttl_class", source.ttl_class.value)
            rows["market_inputs"] = self.storage.market.upsert_market_inputs(batch.market_inputs)
        if batch.macro_series:
            for item in batch.macro_series:
                item.setdefault("source_id", source.id)
                item.setdefault("version_hash", version_hash)
                item.setdefault("retrieved_at", retrieved_at)
            rows["macro_series"] = self.storage.market.upsert_macro_series(batch.macro_series)
        if batch.reference_rows:
            dataset_name = batch.meta.get("dataset") or source.category
            for item in batch.reference_rows:
                item.setdefault("version_hash", version_hash)
                item.setdefault("retrieved_at", retrieved_at)
            rows["reference_datasets"] = self.storage.reference.replace_dataset(
                dataset_name, source.id, batch.reference_rows
            )

        # The cache entry is the payload plus its provenance.
        self.cache.put(
            cache_key,
            payload,
            source.ttl_class,
            source.ttl_for(source.ttl_class),
            metadata={
                "source_id": source.id,
                "category": source.category,
                "as_of_date": as_of,
                "version_hash": version_hash,
                "license": source.license,
                "redistribute": source.redistribute,
                "url": source.endpoint,
                "bytes": outcome.bytes,
            },
        )

        self._record_attempt(
            source,
            run_id,
            SourceAttemptStatus.SUCCESS,
            outcome.latency_ms,
            None,
            f"{sum(rows.values())} rows",
            version_hash=version_hash,
            as_of_date=as_of,
            http_status=outcome.http_status,
            retries=outcome.retries,
        )

        return IngestResult(
            source_id=source.id,
            category=source.category,
            status=SourceAttemptStatus.SUCCESS,
            rows=rows,
            total_rows=sum(rows.values()),
            latency_ms=outcome.latency_ms,
            version_hash=version_hash,
            confidence=ConfidenceFlag.FRESH,
            cache_key=cache_key,
            provenance=provenance,
            detail=f"{sum(rows.values())} rows written",
        )

    def _record_attempt(
        self,
        source: SourceSpec,
        run_id: str | None,
        status: SourceAttemptStatus,
        latency_ms: float,
        error_code: str | None,
        detail: str | None,
        *,
        version_hash: str | None = None,
        as_of_date=None,
        http_status: int | None = None,
        retries: int = 0,
        confidence: ConfidenceFlag | None = None,
    ) -> None:
        self.storage.attempts.record(
            {
                "run_id": run_id,
                "source_id": source.id,
                "category": source.category,
                "status": status,
                "latency_ms": latency_ms,
                "error_code": error_code,
                "detail": detail,
                "http_status": http_status,
                "retries": retries,
                "as_of_date": as_of_date,
                "version_hash": version_hash,
                "confidence": confidence,
                "retrieval_ts": datetime.now(UTC).replace(tzinfo=None),
            }
        )


def _missing_credential(source: SourceSpec) -> str | None:
    """The reason a source cannot be fetched, or ``None`` when it can.

    The declared SEC User-Agent is satisfied by the application's own settings,
    so it is not treated as missing.
    """

    credential = source.credential
    if not credential.required:
        return None
    if credential.env == "VALOR_EDGAR_USER_AGENT":
        return None
    if credential.env and get_env_value(credential.env):
        return None
    return credential.missing_message()


def _company_id_from_key(key: str) -> str | None:
    """Derive the company id from a key such as ``cik=0000320193``."""

    for part in key.split(";"):
        if part.startswith("cik="):
            cik = part.split("=", 1)[1].strip().zfill(10)
            return f"cik_{cik}"
    return None


def _file_hash(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


__all__ = ["Ingestor", "IngestResult", "TtlClass"]
