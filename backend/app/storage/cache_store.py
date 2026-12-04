"""Database-backed cache tiers.

The PRD's cache design (FR-1.3) has three tiers: hot and warm live in Redis,
cold lives in DuckDB + Parquet. Locally we do not run Redis, so the **same
interface** is implemented over the local DuckDB file — the tiers differ only in
their TTL, which is what the registry declares per source.

Swapping in Redis later means implementing the same :class:`CacheTier` protocol
against Redis and handing it to :class:`app.data.cache.CacheManager`; nothing
else changes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.data.cache import CacheEntry, CacheTier
from app.schemas.provenance import ConfidenceFlag, TtlClass
from app.storage.repository import CacheRepository


def _aware(value: datetime | None) -> datetime | None:
    """Normalise a timestamp to naive UTC (DuckDB stores TIMESTAMP)."""

    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def _aware_out(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC)


class DatabaseTier(CacheTier):
    """A cache tier persisted in the local DuckDB file."""

    def __init__(self, repository: CacheRepository, ttl_class: TtlClass) -> None:
        self.repository = repository
        self.ttl_class = ttl_class
        self.hits = 0
        self.misses = 0

    # -- CacheTier -------------------------------------------------------
    def get(self, key: str) -> CacheEntry | None:
        row = self.repository.get(key)
        if row is None:
            self.misses += 1
            return None
        expires_at = _aware_out(row.get("expires_at"))
        stored_at = _aware_out(row.get("retrieved_at")) or datetime.now(UTC)
        metadata = {
            "source_id": row.get("source_id"),
            "category": row.get("category"),
            "as_of_date": row.get("as_of_date"),
            "version_hash": row.get("version_hash"),
            "license": row.get("license"),
            "redistribute": row.get("redistribute"),
            "url": row.get("url"),
            "bytes": row.get("bytes"),
        }
        confidence = _confidence(row.get("confidence"))
        entry = CacheEntry(
            key=key,
            value=row.get("value"),
            stored_at=stored_at,
            expires_at=expires_at or stored_at,
            ttl_class=self.ttl_class,
            confidence=confidence,
            metadata=metadata,
        )
        if entry.is_fresh():
            self.hits += 1
            return entry
        entry.confidence = ConfidenceFlag.STALE
        self.misses += 1
        return entry

    def put(self, entry: CacheEntry) -> None:
        metadata = entry.metadata or {}
        self.repository.put(
            {
                "cache_key": entry.key,
                "source_id": metadata.get("source_id") or "unknown",
                "category": metadata.get("category"),
                "tier": entry.ttl_class.value,
                "value": entry.value,
                "as_of_date": metadata.get("as_of_date"),
                "retrieved_at": _aware(entry.stored_at),
                "expires_at": _aware(entry.expires_at),
                "version_hash": metadata.get("version_hash"),
                "confidence": entry.confidence.value,
                "license": metadata.get("license"),
                "redistribute": bool(metadata.get("redistribute", False)),
                "url": metadata.get("url"),
                "bytes": metadata.get("bytes"),
            }
        )

    def delete(self, key: str) -> None:
        self.repository.delete(key)

    def stats(self) -> dict[str, Any]:
        return {
            "tier": self.ttl_class.value,
            "backend": "duckdb",
            "hits": self.hits,
            "misses": self.misses,
        }


def _confidence(value: Any) -> ConfidenceFlag:
    try:
        return ConfidenceFlag(str(value))
    except ValueError:
        return ConfidenceFlag.CACHED
