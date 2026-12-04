"""Provenance and data-quality contracts (PRD FR-1.5, FR-1.6, FR-4.4).

No number may enter a calculation without a :class:`Provenance` record attached
(PRD FR-1.5). The record answers, for any displayed figure: *which source, fetched
when, as of what date, which version, and how much do we trust it.*
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConfidenceFlag(StrEnum):
    """Trust level of a resolved value (PRD FR-1.5 / FR-1.6)."""

    FRESH = "FRESH"
    """Fetched live and within its TTL."""

    STALE = "STALE"
    """Served from cache past its TTL because the upstream source failed."""

    CACHED = "CACHED"
    """Served from cache inside its TTL (warm/cold tier hit)."""

    MANUAL = "MANUAL"
    """Supplied by a human reviewer through the enrichment queue (FR-1.7)."""

    DERIVED = "DERIVED"
    """Computed locally from other provenanced values (e.g. a bridge component)."""

    UNVERIFIED = "UNVERIFIED"
    """Provenance could not be established — must never reach an engine."""


class TtlClass(StrEnum):
    """Cache tier of a source (PRD FR-1.3)."""

    HOT = "hot"
    WARM = "warm"
    COLD = "cold"


class AccessMethod(StrEnum):
    """How the resolver talks to a source (PRD FR-1.1)."""

    HTTP_JSON = "http_json"
    HTTP_CSV = "http_csv"
    HTTP_XML = "http_xml"
    BULK_ZIP = "bulk_zip"
    XLSX_STATIC = "xlsx_static"
    FTP_ARCHIVE = "ftp_archive"
    MANUAL_QUEUE = "manual_queue"
    PAID_RESERVED = "paid_reserved"


class SourceAttemptStatus(StrEnum):
    """Outcome of one cascade attempt (PRD FR-1.2)."""

    SUCCESS = "SUCCESS"
    NOT_FOUND = "NOT_FOUND"
    RATE_LIMITED = "RATE_LIMITED"
    MALFORMED = "MALFORMED"
    STALE = "STALE"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"
    SKIPPED = "SKIPPED"


class Provenance(BaseModel):
    """Provenance stamp carried by every stored value (PRD FR-1.5)."""

    model_config = ConfigDict(frozen=True)

    source_id: str = Field(..., description="Registry id of the source that produced the value.")
    category: str = Field(..., description="Input category the value satisfies.")
    retrieval_ts: datetime = Field(..., description="UTC timestamp of the retrieval.")
    as_of_date: date = Field(..., description="Effective date of the underlying datum.")
    version_hash: str = Field(..., description="sha256 of the canonical payload (16 hex chars).")
    confidence: ConfidenceFlag = ConfidenceFlag.FRESH
    ttl_class: TtlClass = TtlClass.WARM
    license: str | None = Field(default=None, description="SPDX-ish license id from the registry.")
    redistribute: bool = Field(
        default=False, description="Whether derived data may be exported (NFR-7)."
    )
    url: str | None = Field(default=None, description="Canonical URL of the upstream datum.")
    notes: str | None = None

    @staticmethod
    def version_hash_of(payload: Any) -> str:
        """Deterministic hash of a payload — the dataset version stamp (NFR-3)."""

        canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def as_payload(self) -> dict[str, Any]:
        """Compact string form used inside ``ValuationBrief.provenance`` (PRD B1)."""

        return f"{self.source_id}@{self.version_hash}"


class SourceAttempt(BaseModel):
    """One line of the cascade log (PRD FR-1.2, FR-4.4)."""

    run_id: str | None = None
    source_id: str
    category: str
    status: SourceAttemptStatus
    latency_ms: float = 0.0
    error_code: str | None = None
    detail: str | None = None
    retrieval_ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    as_of_date: date | None = None
    version_hash: str | None = None
    confidence: ConfidenceFlag | None = None
    http_status: int | None = None
    retries: int = 0


class ResolvedValue(BaseModel):
    """A single provenanced datum returned by the cascade resolver."""

    category: str
    key: str
    value: Any
    unit: str | None = None
    provenance: Provenance
    attempts: list[SourceAttempt] = Field(default_factory=list)
    stale: bool = False
    manual_required: bool = False
