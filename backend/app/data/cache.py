"""Cache tiers: hot / warm / cold (PRD FR-1.3).

* **hot**  — Redis, seconds-to-an-hour TTL (FRED / Treasury / DefiLlama / CoinGecko).
* **warm** — Redis, minutes-to-a-day TTL (Yahoo / FMP peers & beta).
* **cold** — DuckDB + Parquet, persistent and versioned (EDGAR bulk, Damodaran,
  Fama–French, World Bank).

The in-process implementations below are the reference semantics used by the
tests; the Redis/DuckDB drivers plug into the same interfaces when the
infrastructure is provisioned.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.schemas.provenance import ConfidenceFlag, TtlClass


@dataclass(slots=True)
class CacheEntry:
    """A cached datum together with its provenance."""

    key: str
    value: Any
    stored_at: datetime
    expires_at: datetime
    ttl_class: TtlClass
    confidence: ConfidenceFlag = ConfidenceFlag.CACHED
    metadata: dict[str, Any] | None = None

    def is_fresh(self, now: datetime | None = None) -> bool:
        return (now or datetime.now(UTC)) < self.expires_at


class CacheTier(ABC):
    """Common interface for every tier."""

    ttl_class: TtlClass

    @abstractmethod
    def get(self, key: str) -> CacheEntry | None: ...

    @abstractmethod
    def put(self, entry: CacheEntry) -> None: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    def stats(self) -> dict[str, Any]:  # pragma: no cover - trivial
        return {"tier": self.ttl_class.value}


class MemoryTier(CacheTier):
    """In-process tier used by the reference implementation and the tests."""

    def __init__(self, ttl_class: TtlClass) -> None:
        self.ttl_class = ttl_class
        self._entries: dict[str, CacheEntry] = {}
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> CacheEntry | None:
        entry = self._entries.get(key)
        if entry is None:
            self.misses += 1
            return None
        if not entry.is_fresh():
            # Expired: keep the payload but flag it STALE for the degradation policy.
            entry.confidence = ConfidenceFlag.STALE
            self.misses += 1
            return entry
        self.hits += 1
        return entry

    def put(self, entry: CacheEntry) -> None:
        self._entries[entry.key] = entry

    def delete(self, key: str) -> None:
        self._entries.pop(key, None)

    def stats(self) -> dict[str, Any]:
        return {
            "tier": self.ttl_class.value,
            "entries": len(self._entries),
            "hits": self.hits,
            "misses": self.misses,
        }


class CacheManager:
    """Routes lookups across the three tiers and applies the degradation policy.

    The tiers are injected so the same manager works with the in-process
    reference implementation, the local DuckDB store, or Redis in production —
    only the backend differs (PRD FR-1.3).
    """

    def __init__(
        self,
        hot: CacheTier | None = None,
        warm: CacheTier | None = None,
        cold: CacheTier | None = None,
    ) -> None:
        self.hot = hot if hot is not None else MemoryTier(TtlClass.HOT)
        self.warm = warm if warm is not None else MemoryTier(TtlClass.WARM)
        self.cold = cold if cold is not None else MemoryTier(TtlClass.COLD)

    def tier(self, ttl_class: TtlClass) -> CacheTier:
        return {TtlClass.HOT: self.hot, TtlClass.WARM: self.warm, TtlClass.COLD: self.cold}[
            ttl_class
        ]

    def get(self, key: str, ttl_class: TtlClass | None = None) -> CacheEntry | None:
        """Look in the requested tier first, then fall through to colder tiers."""

        order = [ttl_class] if ttl_class else [TtlClass.HOT, TtlClass.WARM, TtlClass.COLD]
        if not ttl_class:
            order = [TtlClass.HOT, TtlClass.WARM, TtlClass.COLD]
        for tier in order:
            entry = self.tier(tier).get(key)
            if entry is not None and entry.is_fresh():
                return entry
        return None

    def get_stale(self, key: str) -> CacheEntry | None:
        """Degradation policy (FR-1.6): serve an expired value flagged STALE."""

        for tier in (self.hot, self.warm, self.cold):
            entry = tier.get(key)
            if entry is not None:
                entry.confidence = ConfidenceFlag.STALE
                return entry
        return None

    def put(
        self,
        key: str,
        value: Any,
        ttl_class: TtlClass,
        ttl_seconds: int,
        metadata: dict[str, Any] | None = None,
    ) -> CacheEntry:
        now = datetime.now(UTC)
        entry = CacheEntry(
            key=key,
            value=value,
            stored_at=now,
            expires_at=now.fromtimestamp(now.timestamp() + ttl_seconds, tz=UTC),
            ttl_class=ttl_class,
            metadata=metadata,
        )
        self.tier(ttl_class).put(entry)
        return entry

    def stats(self) -> dict[str, Any]:
        return {
            "hot": self.hot.stats(),
            "warm": self.warm.stats(),
            "cold": self.cold.stats(),
        }


class ParquetColdStore:
    """Filesystem-backed cold tier placeholder (DuckDB + Parquet, PRD A6)."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def write(self, dataset: str, payload: Any, version_hash: str) -> Path:
        """Write a versioned JSON-lines artefact (Parquet conversion lands in P0)."""

        bucket = self.root / dataset
        bucket.mkdir(parents=True, exist_ok=True)
        target = bucket / f"{version_hash}.jsonl"
        rows = payload if isinstance(payload, list) else [payload]
        with target.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, default=str, sort_keys=True))
                handle.write("\n")
        return target

    def versions(self, dataset: str) -> list[str]:
        bucket = self.root / dataset
        if not bucket.exists():
            return []
        return sorted(p.stem for p in bucket.glob("*.jsonl"))


def utc_now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    return datetime.now(UTC).date()


__all__ = [
    "CacheEntry",
    "CacheManager",
    "CacheTier",
    "MemoryTier",
    "ParquetColdStore",
    "today",
    "utc_now",
]
