"""Manual enrichment queue (PRD FR-1.7).

*"Manual enrichment queue: precedent transactions, private-company statements,
company ESG — queued as tasks with reviewer sign-off."*

This is the escape hatch that keeps AC-2 honest: when the free cascade cannot
produce an input, the request is queued with a reason instead of failing.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class EnrichmentStatus(StrEnum):
    QUEUED = "QUEUED"
    IN_REVIEW = "IN_REVIEW"
    SIGNED_OFF = "SIGNED_OFF"
    REJECTED = "REJECTED"


@dataclass(slots=True)
class EnrichmentTask:
    """One queued manual input."""

    id: str
    category: str
    key: str
    reason: str
    run_id: str | None = None
    status: EnrichmentStatus = EnrichmentStatus.QUEUED
    reviewer: str | None = None
    value: Any = None
    detail: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    signed_off_at: datetime | None = None

    def sign_off(self, reviewer: str, value: Any) -> EnrichmentTask:
        """Reviewer sign-off (FR-1.7) — the value becomes MANUAL provenance."""

        self.reviewer = reviewer
        self.value = value
        self.status = EnrichmentStatus.SIGNED_OFF
        self.signed_off_at = datetime.now(UTC)
        return self


class EnrichmentQueue:
    """In-process queue; the Postgres-backed implementation lands in P0."""

    def __init__(self) -> None:
        self._tasks: dict[str, EnrichmentTask] = {}

    @staticmethod
    def _task_id(category: str, key: str) -> str:
        return hashlib.sha256(f"{category}|{key}".encode()).hexdigest()[:12]

    def enqueue(
        self,
        *,
        category: str,
        key: str,
        reason: str,
        run_id: str | None = None,
        detail: str | None = None,
    ) -> EnrichmentTask:
        task_id = self._task_id(category, key)
        existing = self._tasks.get(task_id)
        if existing is not None:
            existing.status = EnrichmentStatus.QUEUED
            existing.detail = detail or existing.detail
            return existing
        task = EnrichmentTask(
            id=task_id,
            category=category,
            key=key,
            reason=reason,
            run_id=run_id,
            detail=detail,
        )
        self._tasks[task_id] = task
        return task

    def list(self, status: EnrichmentStatus | None = None) -> list[EnrichmentTask]:
        tasks = list(self._tasks.values())
        if status is not None:
            tasks = [t for t in tasks if t.status is status]
        return sorted(tasks, key=lambda t: t.created_at)

    def get(self, task_id: str) -> EnrichmentTask | None:
        return self._tasks.get(task_id)

    def sign_off(self, task_id: str, reviewer: str, value: Any) -> EnrichmentTask | None:
        task = self._tasks.get(task_id)
        if task is None:
            return None
        return task.sign_off(reviewer, value)

    def __len__(self) -> int:
        return len(self._tasks)
