"""Provenance helpers — the guarantee that no un-provenanced number reaches an engine.

PRD FR-1.5: *"Every stored value carries source_id, retrieval_ts, as_of_date,
version_hash, confidence_flag. No un-provenanced number may enter a calculation."*
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from app.data.registry import SourceSpec
from app.schemas.provenance import ConfidenceFlag, Provenance, TtlClass


class UnprovenancedValueError(ValueError):
    """Raised when a value without provenance is used in a calculation."""

    def __init__(self, key: str) -> None:
        super().__init__(
            f"value '{key}' has no provenance; refusing to use it in a calculation (PRD FR-1.5)"
        )
        self.key = key


def build_provenance(
    source: SourceSpec,
    *,
    as_of_date: date,
    payload: Any,
    confidence: ConfidenceFlag = ConfidenceFlag.FRESH,
    retrieval_ts: datetime | None = None,
    url: str | None = None,
) -> Provenance:
    """Create a provenance stamp for a value produced by ``source``."""

    return Provenance(
        source_id=source.id,
        category=source.category,
        retrieval_ts=retrieval_ts or datetime.now(UTC),
        as_of_date=as_of_date,
        version_hash=Provenance.version_hash_of(payload),
        confidence=confidence,
        ttl_class=source.ttl_class,
        license=source.license,
        redistribute=source.redistribute,
        url=url,
    )


def assert_provenanced(key: str, provenance: Provenance | None) -> Provenance:
    """Guard used by the input-bundle builder."""

    if provenance is None:
        raise UnprovenancedValueError(key)
    if provenance.confidence == ConfidenceFlag.UNVERIFIED:
        raise UnprovenancedValueError(f"{key} (unverified)")
    return provenance


def dataset_version(provenance_items: list[Provenance]) -> str:
    """Stable hash over the provenance set — the ``dataset_version`` of a run."""

    tokens = sorted(f"{p.source_id}@{p.version_hash}" for p in provenance_items)
    return Provenance.version_hash_of(tokens)


def inputs_hash(payload: Any) -> str:
    """Hash of the *inputs* (not the outputs) — used to prove reproducibility."""

    return Provenance.version_hash_of(payload)


def redistributable_only(provenance_items: list[Provenance]) -> list[Provenance]:
    """Filter for exports: sources flagged ``redistribute=false`` are excluded (NFR-7)."""

    return [p for p in provenance_items if p.redistribute]


def ttl_class_of(source: SourceSpec) -> TtlClass:
    return source.ttl_class
