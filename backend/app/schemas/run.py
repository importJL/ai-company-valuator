"""Run, assumption-set, ensemble and chart contracts (PRD A7/A8, B7/B8, FR-4)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.brief import ValuationBrief
from app.schemas.provenance import Provenance, SourceAttempt


class LifecycleStage(StrEnum):
    PRE_REVENUE = "pre_revenue"
    EARLY_GROWTH = "early_growth"
    GROWTH = "growth"
    MATURE = "mature"
    DECLINING = "declining"
    DISTRESSED = "distressed"


class RunStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class AssumptionSet(BaseModel):
    """Versioned assumption library entry (PRD FR-5.2, A7 ``assumption_sets``)."""

    id: str | None = None
    company_id: str | None = None
    wacc: float | None = None
    cost_of_equity: float | None = None
    erp_vintage: str | None = Field(
        default=None, description='e.g. "2026-01" (Damodaran ERP vintage).'
    )
    tax_rate: float | None = None
    terminal_g: float | None = None
    beta: float | None = None
    risk_free_rate: float | None = None
    seed: int = 42
    version: int = 1
    overrides: dict[str, Any] = Field(default_factory=dict)
    created_by: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ValuationRun(BaseModel):
    """Immutable run record (PRD FR-4.4, A7 ``valuation_runs``)."""

    id: str
    company_id: str
    company_name: str | None = None
    ticker: str | None = None
    as_of: date
    assumption_set_id: str | None = None
    engine_version: str = "0.1.0"
    dataset_version: str = "unversioned"
    seed: int = 42
    status: RunStatus = RunStatus.PENDING
    created_by: str = "anonymous"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    inputs_hash: str = ""
    methods: list[str] = Field(default_factory=list)


class FootballFieldEntry(BaseModel):
    """One bar of the football-field chart (PRD FR-3.4)."""

    method: str
    family: str
    low: float
    mid: float
    high: float
    point: float
    applicable: bool = True
    exclusion_reason: str | None = None
    weight: float = 0.0


class FootballField(BaseModel):
    """Chart payload for ``GET /valuations/{run_id}/football-field``."""

    run_id: str
    currency: str = "USD"
    entries: list[FootballFieldEntry] = Field(default_factory=list)
    consolidated: dict[str, float] = Field(default_factory=dict)
    per_share: dict[str, float] = Field(default_factory=dict)


class EnsembleResult(BaseModel):
    """Consolidated output of the reconciler (PRD FR-3.3, B7/B8)."""

    run_id: str | None = None
    algorithm: str
    point: float
    p10: float
    p25: float | None = None
    p50: float
    p75: float | None = None
    p90: float
    currency: str = "USD"
    weighted_mean: float | None = None
    weighted_median: float | None = None
    geometric_mean: float | None = None
    harmonic_mean: float | None = None
    effective_methods: float = 0.0
    disagreement: float = 0.0
    confidence: float = 0.0
    confidence_band: str = "Indicative only"
    narrative: str = ""
    method_weights: dict[str, float] = Field(default_factory=dict)
    excluded: list[dict[str, str]] = Field(default_factory=list)
    per_share: dict[str, float] = Field(default_factory=dict)
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    briefs: list[ValuationBrief] = Field(default_factory=list)
    status: RunStatus = RunStatus.SUCCEEDED


class DerivationStepModel(BaseModel):
    """One line of the Method Inspector's step-by-step derivation (PRD FR-4.2)."""

    label: str
    formula: str
    substituted: str
    result: float | None = None
    note: str | None = None


class SensitivityModel(BaseModel):
    """Elasticity of the value to one driver (PRD FR-2.3)."""

    driver: str
    elasticity: float
    value_at_base: float
    value_shocked: float
    unit: str = "%"


class EngineDetail(BaseModel):
    """Everything the Method Inspector needs about one engine run."""

    method: str
    derivation: list[DerivationStepModel] = Field(default_factory=list)
    sensitivities: list[SensitivityModel] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    engine_version: str | None = None


class ValuationResponse(BaseModel):
    """Response of ``POST /valuations``."""

    run: ValuationRun
    briefs: list[ValuationBrief] = Field(default_factory=list)
    ensemble: EnsembleResult | None = None
    provenance: list[Provenance] = Field(default_factory=list)
    attempts: list[SourceAttempt] = Field(default_factory=list)
    football_field: FootballField | None = None
    details: dict[str, EngineDetail] = Field(default_factory=dict)
    peers: list[dict[str, Any]] = Field(default_factory=list)
    acquisition: dict[str, Any] | None = Field(
        default=None,
        description="Per-input data status: fresh, stale, missing or failed (with the reason).",
    )
    forecast: dict[str, Any] | None = Field(
        default=None, description="The forecast derived from the company's stored facts."
    )


class BacktestRequest(BaseModel):
    company_id: str | None = None
    deal_set: str | None = Field(default=None, description="Identifier of the historical deal set.")
    methods: list[str] = Field(default_factory=list)
    ensemble_algorithm: str = "auto"
    min_coverage: float = 0.75
    max_coverage: float = 0.85


class BacktestResult(BaseModel):
    """Metrics block from PRD B9."""

    n_deals: int = 0
    mape: float = 0.0
    pinball_10: float = 0.0
    pinball_90: float = 0.0
    coverage_80: float = 0.0
    sharpness: float = 0.0
    skill_vs_best_single: float = 0.0
    per_method_mape: dict[str, float] = Field(default_factory=dict)
    passed: bool = False
    notes: list[str] = Field(default_factory=list)
