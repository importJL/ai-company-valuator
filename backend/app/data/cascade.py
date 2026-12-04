"""Cascading resolver — PRD FR-1.2, FR-1.6, FR-1.7.

*"Cascading resolver: for each input category, try sources in priority order;
fall through on NotFound | RateLimited | Malformed | Stale. Log every attempt with
latency and outcome."*

The resolver never raises for an upstream failure. Worst case it returns a value
flagged ``STALE`` (degradation policy) or enqueues a manual task (FR-1.7).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from app.data.cache import CacheManager
from app.data.enrichment import EnrichmentQueue
from app.data.extractor import ExtractOutcome, SourceExtractor
from app.data.provenance import build_provenance
from app.data.ratelimit import RateLimitGovernor
from app.data.registry import Registry, SourceSpec
from app.schemas.provenance import (
    ConfidenceFlag,
    Provenance,
    ResolvedValue,
    SourceAttempt,
    SourceAttemptStatus,
    TtlClass,
)

logger = logging.getLogger("valor.data.cascade")

MAX_RETRIES_PER_SOURCE = 2


@dataclass(slots=True)
class ResolutionRequest:
    """What the caller needs."""

    category: str
    key: str
    run_id: str | None = None
    as_of: date | None = None
    allow_stale: bool = True
    ttl_class: TtlClass | None = None
    params: dict[str, Any] = field(default_factory=dict)


class CascadeResolver:
    """Walks the registry for a category until a source produces a value."""

    def __init__(
        self,
        registry: Registry,
        cache: CacheManager | None = None,
        governor: RateLimitGovernor | None = None,
        extractors: dict[str, SourceExtractor] | None = None,
        enrichment: EnrichmentQueue | None = None,
        *,
        offline: bool = False,
    ) -> None:
        self.registry = registry
        self.cache = cache if cache is not None else CacheManager()
        self.governor = governor if governor is not None else RateLimitGovernor()
        self.extractors = extractors if extractors is not None else {}
        self.enrichment = enrichment if enrichment is not None else EnrichmentQueue()
        self.offline = offline

    # -- public API ------------------------------------------------------
    async def resolve(self, request: ResolutionRequest) -> ResolvedValue:
        """Resolve one datum, recording every attempt."""

        sources = self.registry.for_category(request.category)
        attempts: list[SourceAttempt] = []
        provenance: list[Provenance] = []

        if not sources:
            self.enrichment.enqueue(
                category=request.category,
                key=request.key,
                reason="NO_SOURCE_REGISTERED",
                run_id=request.run_id,
            )
            return ResolvedValue(
                category=request.category,
                key=request.key,
                value=None,
                provenance=Provenance(
                    source_id="none",
                    category=request.category,
                    retrieval_ts=datetime.now(UTC),
                    as_of_date=request.as_of or datetime.now(UTC).date(),
                    version_hash=Provenance.version_hash_of(None),
                    confidence=ConfidenceFlag.UNVERIFIED,
                ),
                attempts=attempts,
                manual_required=True,
            )

        for source in sources:
            attempt, outcome, prov = await self._try_source(source, request)
            attempts.append(attempt)
            if attempt.status is SourceAttemptStatus.SUCCESS and prov is not None:
                provenance.append(prov)
                return ResolvedValue(
                    category=request.category,
                    key=request.key,
                    value=outcome.value if outcome else None,
                    unit=outcome.unit if outcome else None,
                    provenance=prov,
                    attempts=attempts,
                    stale=False,
                )

        # Degradation policy (FR-1.6): serve a stale cached value rather than fail.
        if request.allow_stale:
            stale_entry = self.cache.get_stale(f"{sources[0].id}:{request.key}")
            if stale_entry is not None:
                stale_prov = build_provenance(
                    sources[0],
                    as_of_date=request.as_of or datetime.now(UTC).date(),
                    payload=stale_entry.value,
                    confidence=ConfidenceFlag.STALE,
                )
                return ResolvedValue(
                    category=request.category,
                    key=request.key,
                    value=stale_entry.value,
                    provenance=stale_prov,
                    attempts=attempts,
                    stale=True,
                )

        reason = attempts[-1].error_code if attempts else "UNKNOWN"
        self.enrichment.enqueue(
            category=request.category,
            key=request.key,
            reason=reason or "UNRESOLVED",
            run_id=request.run_id,
            detail=attempts[-1].detail if attempts else None,
        )
        return ResolvedValue(
            category=request.category,
            key=request.key,
            value=None,
            provenance=Provenance(
                source_id="none",
                category=request.category,
                retrieval_ts=datetime.now(UTC),
                as_of_date=request.as_of or datetime.now(UTC).date(),
                version_hash=Provenance.version_hash_of(None),
                confidence=ConfidenceFlag.UNVERIFIED,
            ),
            attempts=attempts,
            manual_required=True,
        )

    async def resolve_many(self, requests: list[ResolutionRequest]) -> list[ResolvedValue]:
        """Resolve several categories concurrently (each source keeps its own limits)."""

        return list(await asyncio.gather(*(self.resolve(r) for r in requests)))

    # -- internals -------------------------------------------------------
    async def _try_source(
        self, source: SourceSpec, request: ResolutionRequest
    ) -> tuple[SourceAttempt, ExtractOutcome | None, Provenance | None]:
        cache_key = f"{source.id}:{request.key}"

        breaker = self.governor.breaker_for(source.id)
        if breaker.is_open:
            attempt = SourceAttempt(
                run_id=request.run_id,
                source_id=source.id,
                category=source.category,
                status=SourceAttemptStatus.SKIPPED,
                error_code="CIRCUIT_OPEN",
                detail=f"circuit open, cooldown {breaker.remaining_cooldown():.0f}s",
            )
            return attempt, None, None

        cached = self.cache.get(cache_key, source.ttl_class)
        if cached is not None and cached.is_fresh():
            prov = build_provenance(
                source,
                as_of_date=request.as_of or datetime.now(UTC).date(),
                payload=cached.value,
                confidence=ConfidenceFlag.CACHED,
            )
            attempt = SourceAttempt(
                run_id=request.run_id,
                source_id=source.id,
                category=source.category,
                status=SourceAttemptStatus.SUCCESS,
                latency_ms=0.0,
                detail="cache hit",
                version_hash=prov.version_hash,
                confidence=ConfidenceFlag.CACHED,
            )
            return (
                attempt,
                ExtractOutcome(status=SourceAttemptStatus.SUCCESS, value=cached.value),
                prov,
            )

        extractor = self.extractors.get(source.id)
        if extractor is None:
            attempt = SourceAttempt(
                run_id=request.run_id,
                source_id=source.id,
                category=source.category,
                status=SourceAttemptStatus.SKIPPED,
                error_code="NO_EXTRACTOR",
                detail="no extractor bound for this source",
            )
            return attempt, None, None

        outcome: ExtractOutcome | None = None
        retries = 0
        for attempt_index in range(MAX_RETRIES_PER_SOURCE + 1):
            await self.governor.acquire(
                source.id, source.rate_limit.requests, source.rate_limit.per_seconds
            )
            outcome = await extractor.extract(source, request.key)
            outcome.retries = attempt_index
            retries = attempt_index
            if outcome.status is not SourceAttemptStatus.RATE_LIMITED:
                break
            if attempt_index < MAX_RETRIES_PER_SOURCE:
                delay = RateLimitGovernor.backoff_delay(attempt_index)
                logger.warning("rate limited by %s; retrying in %.2fs", source.id, delay)
                await asyncio.sleep(delay)

        if outcome is None:  # pragma: no cover - defensive
            outcome = ExtractOutcome(status=SourceAttemptStatus.ERROR, error_code="NO_OUTCOME")

        if outcome.status is SourceAttemptStatus.SUCCESS:
            breaker.record_success()
            self.cache.put(
                cache_key,
                outcome.value,
                source.ttl_class,
                source.ttl_for(source.ttl_class),
                metadata={"category": source.category},
            )
            prov = build_provenance(
                source,
                as_of_date=outcome.as_of_date or request.as_of or datetime.now(UTC).date(),
                payload=outcome.value,
                confidence=ConfidenceFlag.FRESH,
                url=source.endpoint,
            )
            attempt = SourceAttempt(
                run_id=request.run_id,
                source_id=source.id,
                category=source.category,
                status=SourceAttemptStatus.SUCCESS,
                latency_ms=outcome.latency_ms,
                error_code=None,
                detail=None,
                as_of_date=prov.as_of_date,
                version_hash=prov.version_hash,
                confidence=ConfidenceFlag.FRESH,
                http_status=outcome.http_status,
                retries=retries,
            )
            return attempt, outcome, prov

        if outcome.http_status in (403, 429):
            breaker.record_failure()

        attempt = SourceAttempt(
            run_id=request.run_id,
            source_id=source.id,
            category=source.category,
            status=outcome.status,
            latency_ms=outcome.latency_ms,
            error_code=outcome.error_code,
            detail=outcome.detail,
            http_status=outcome.http_status,
            retries=retries,
        )
        return attempt, outcome, None
