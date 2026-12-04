"""Source Registry — declarative, validated catalogue of every upstream data source.

PRD FR-1.1: *"A declarative Source Registry (YAML) defines each source: id, category,
access_method, endpoint, rate_limit, ttl_hot, ttl_warm, ttl_cold, license, priority."*

The registry is **data only**: replacing a vendor is an edit to ``sources.yaml`` and
never a code change (PRD A11 risk mitigation).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.provenance import AccessMethod, TtlClass

DEFAULT_REGISTRY_PATH = Path(__file__).with_name("sources.yaml")


class RateLimit(BaseModel):
    """Token-bucket parameters for a source (PRD FR-1.6)."""

    model_config = ConfigDict(frozen=True)

    requests: int = Field(default=10, ge=1)
    per_seconds: float = Field(default=1.0, gt=0)

    @property
    def rate_per_second(self) -> float:
        return self.requests / self.per_seconds


class CredentialSpec(BaseModel):
    """What a source needs before it can be fetched.

    ``required`` is true when the source cannot be fetched at all without it.
    The SEC's declared User-Agent is modelled the same way even though it is a
    policy declaration rather than a secret — the SEC refuses traffic that
    omits it.
    """

    model_config = ConfigDict(frozen=True)

    required: bool = False
    env: str | None = Field(default=None, description="Environment variable holding the value.")
    header: str | None = Field(default=None, description="HTTP header the value is sent in.")
    query: str | None = Field(default=None, description="Query parameter the value is sent in.")
    scheme: str | None = Field(default=None, description="e.g. Bearer, Basic")
    notes: str | None = None

    def is_present(self, environ: dict[str, str] | None = None) -> bool:
        from app.config import get_env_value

        if not self.env:
            return False
        value = environ.get(self.env) if environ is not None else get_env_value(self.env)
        return bool(value)

    def missing_message(self) -> str:
        return (
            f"this source requires the {self.env} environment variable"
            f"{' — ' + self.notes if self.notes else ''}"
        )


class SourceSpec(BaseModel):
    """One registry entry."""

    model_config = ConfigDict(frozen=True)

    id: str
    category: str
    access_method: AccessMethod
    endpoint: str
    rate_limit: RateLimit = Field(default_factory=RateLimit)
    ttl_hot: int = 3600
    ttl_warm: int = 86400
    ttl_cold: int = 31_536_000
    license: str = "unknown"
    priority: int = 100
    redistribute: bool = False
    parser: str | None = None
    ttl_class: TtlClass = TtlClass.WARM
    credential: CredentialSpec = Field(default_factory=CredentialSpec)
    notes: str | None = None
    enabled: bool = True

    @model_validator(mode="after")
    def _check_ttls(self) -> SourceSpec:
        if self.ttl_hot > self.ttl_warm or self.ttl_warm > self.ttl_cold:
            raise ValueError(
                f"source '{self.id}': expected ttl_hot <= ttl_warm <= ttl_cold, "
                f"got {self.ttl_hot}/{self.ttl_warm}/{self.ttl_cold}"
            )
        return self

    def ttl_for(self, ttl_class: TtlClass) -> int:
        return {
            TtlClass.HOT: self.ttl_hot,
            TtlClass.WARM: self.ttl_warm,
            TtlClass.COLD: self.ttl_cold,
        }[ttl_class]


class Registry(BaseModel):
    """The parsed registry."""

    model_config = ConfigDict(frozen=True)

    registry_version: str = "unversioned"
    sources: list[SourceSpec] = Field(default_factory=list)

    # -- lookups ---------------------------------------------------------
    def by_id(self, source_id: str) -> SourceSpec | None:
        return next((s for s in self.sources if s.id == source_id), None)

    def for_category(self, category: str) -> list[SourceSpec]:
        """Sources for a category, ordered by ``priority`` ascending (cascade order)."""

        return sorted(
            (s for s in self.sources if s.category == category and s.enabled),
            key=lambda s: (s.priority, s.id),
        )

    def categories(self) -> list[str]:
        return sorted({s.category for s in self.sources})

    def manual_sources(self) -> list[SourceSpec]:
        return [s for s in self.sources if s.access_method == AccessMethod.MANUAL_QUEUE]

    def __iter__(self) -> Iterator[SourceSpec]:  # pragma: no cover - convenience
        return iter(self.sources)

    def __len__(self) -> int:  # pragma: no cover - convenience
        return len(self.sources)


def load_registry(path: str | Path | None = None) -> Registry:
    """Load and validate the YAML registry."""

    target = Path(path) if path else DEFAULT_REGISTRY_PATH
    raw: dict[str, Any] = yaml.safe_load(target.read_text(encoding="utf-8")) or {}

    defaults: dict[str, Any] = dict(raw.get("defaults") or {})
    sources: list[dict[str, Any]] = []
    for entry in raw.get("sources") or []:
        merged = {**defaults, **entry}
        # allow "notes" to be a folded YAML block
        if isinstance(merged.get("notes"), str):
            merged["notes"] = " ".join(merged["notes"].split())
        sources.append(merged)

    registry = Registry(
        registry_version=str(raw.get("registry_version", "unversioned")), sources=sources
    )

    ids = [s.id for s in registry.sources]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate source ids in registry: {sorted(dupes)}")
    return registry


@lru_cache(maxsize=4)
def get_registry(path: str | None = None) -> Registry:
    """Cached registry access (cold tier: the file changes rarely)."""

    return load_registry(path)


def describe(
    registry: Registry,
    categories: Iterable[str] | None = None,
    credential_overrides: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Serialisable description used by ``GET /sources`` and the Source Health frame.

    ``credential_overrides`` carries values that satisfy a credential without an
    environment variable — e.g. the declared SEC User-Agent, which comes from the
    application settings.
    """

    wanted = set(categories) if categories else None
    overrides = credential_overrides or {}
    rows: list[dict[str, Any]] = []
    for src in registry.sources:
        if wanted and src.category not in wanted:
            continue
        rows.append(
            {
                "id": src.id,
                "category": src.category,
                "access_method": src.access_method.value,
                "endpoint": src.endpoint,
                "rate_limit": src.rate_limit.model_dump(),
                "ttl": {
                    "hot": src.ttl_hot,
                    "warm": src.ttl_warm,
                    "cold": src.ttl_cold,
                },
                "ttl_class": src.ttl_class.value,
                "license": src.license,
                "redistribute": src.redistribute,
                "priority": src.priority,
                "parser": src.parser,
                "enabled": src.enabled,
                "credential": {
                    "required": src.credential.required,
                    "env": src.credential.env,
                    "header": src.credential.header,
                    "query": src.credential.query,
                    "scheme": src.credential.scheme,
                    "notes": src.credential.notes,
                    "present": src.credential.is_present()
                    or bool(overrides.get(src.credential.env or "")),
                },
                "notes": src.notes,
            }
        )
    return rows
