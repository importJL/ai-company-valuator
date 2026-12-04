"""Audit trail — immutable run records (PRD FR-4.4, A7 ``audit_log``).

Every run stores the input hash, dataset versions, seed, engine versions and
operator, so a result can be reproduced years later (PRD NFR-3, AC-5).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.schemas.provenance import Provenance, SourceAttempt


@dataclass(slots=True)
class AuditRecord:
    """One immutable entry of the audit log."""

    run_id: str
    actor: str
    action: str
    payload_hash: str
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "actor": self.actor,
            "action": self.action,
            "payload_hash": self.payload_hash,
            "ts": self.ts.isoformat(),
            "payload": self.payload,
        }


class RunStore:
    """In-memory run store with optional JSONL persistence.

    Postgres replaces this in P0 (the PRD's ``valuation_runs`` / ``audit_log``
    tables); the interface stays the same.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self._runs: dict[str, dict[str, Any]] = {}
        self._audit: list[AuditRecord] = []
        self.details: dict[str, dict[str, Any]] = {}
        self.peers: dict[str, list[dict[str, Any]]] = {}
        self._path = Path(path) if path else None
        if self._path:
            self._path.parent.mkdir(parents=True, exist_ok=True)

    # -- runs ------------------------------------------------------------
    def save_run(self, run: dict[str, Any]) -> None:
        self._runs[str(run["id"])] = run

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self._runs.get(run_id)

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        runs = sorted(self._runs.values(), key=lambda r: r.get("created_at", ""), reverse=True)
        return runs[:limit]

    # -- audit -----------------------------------------------------------
    def append_audit(self, record: AuditRecord) -> AuditRecord:
        self._audit.append(record)
        self._persist(record)
        return record

    def audit_for(self, run_id: str) -> list[AuditRecord]:
        return [r for r in self._audit if r.run_id == run_id]

    def all_audit(self) -> list[AuditRecord]:
        return list(self._audit)

    # -- persistence -----------------------------------------------------
    def _persist(self, record: AuditRecord) -> None:
        if not self._path:
            return
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record.to_dict(), default=str) + "\n")


def build_audit_record(
    *,
    run_id: str,
    actor: str,
    action: str,
    payload: dict[str, Any],
    provenance: list[Provenance] | None = None,
    attempts: list[SourceAttempt] | None = None,
) -> AuditRecord:
    """Create the audit record for a run, hashing the reproducible inputs."""

    body: dict[str, Any] = dict(payload)
    if provenance:
        body["provenance"] = [p.as_payload() for p in provenance]
    if attempts:
        body["source_attempts"] = [
            {
                "source_id": a.source_id,
                "category": a.category,
                "status": a.status.value,
                "latency_ms": a.latency_ms,
                "error_code": a.error_code,
            }
            for a in attempts
        ]
    return AuditRecord(
        run_id=run_id,
        actor=actor,
        action=action,
        payload_hash=Provenance.version_hash_of(body),
        payload=body,
    )
