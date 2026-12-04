"""Canonical valuation contracts (PRD Part B §B1–B2).

``ValuationBrief`` mirrors the Part B dataclass field-for-field so that the
frontend, the audit trail and the export writers all speak one shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.provenance import Provenance

ValueBasis = Literal["enterprise", "equity", "per_share"]
MethodFamily = Literal[
    "income", "market", "cost", "hybrid", "emerging", "digital", "simulation", "unit"
]
QuantileMap = dict[str, float]


class ValuationBrief(BaseModel):
    """Every method emits exactly one of these (PRD B1)."""

    model_config = ConfigDict(frozen=True)

    method: str = Field(..., description='Stable method id, e.g. "dcf_enterprise".')
    family: MethodFamily
    value_basis: ValueBasis
    point: float
    quantiles: QuantileMap = Field(
        default_factory=dict, description='{"p10","p25","p50","p75","p90"}.'
    )
    currency: str = "USD"
    applicable: bool = True
    exclusion_reason: str | None = None
    data_quality: float = Field(default=0.0, ge=0.0, le=1.0, description="q_m (PRD B3).")
    applicability: float = Field(default=0.0, ge=0.0, le=1.0, description="a_m (PRD B2.2).")
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, Any] = Field(default_factory=dict)
    provenance: list[str] = Field(
        default_factory=list, description="source_id@version_hash tokens."
    )
    provenance_detail: list[Provenance] = Field(default_factory=list)

    @property
    def p10(self) -> float | None:
        return self.quantiles.get("p10")

    @property
    def p50(self) -> float | None:
        return self.quantiles.get("p50")

    @property
    def p90(self) -> float | None:
        return self.quantiles.get("p90")

    def with_provenance(self, items: list[Provenance]) -> ValuationBrief:
        """Attach full provenance records (tokens are derived automatically)."""

        return self.model_copy(
            update={
                "provenance_detail": items,
                "provenance": [p.as_payload() for p in items],
            }
        )


class EquityBrief(BaseModel):
    """A brief normalised to equity value by the central bridge (PRD B2.3)."""

    model_config = ConfigDict(frozen=True)

    brief: ValuationBrief
    point: float
    quantiles: QuantileMap = Field(default_factory=dict)
    currency: str = "USD"
    per_share: float | None = None
    per_share_quantiles: QuantileMap = Field(default_factory=dict)


@dataclass(slots=True)
class DerivationStep:
    """One line of the step-by-step derivation rendered by the Method Inspector (FR-4.2)."""

    label: str
    formula: str
    substituted: str
    result: float | None = None
    note: str | None = None


@dataclass(slots=True)
class Sensitivity:
    """Partial derivative dV/dx for one driver (FR-2.3)."""

    driver: str
    elasticity: float
    value_at_base: float
    value_shocked: float
    unit: str = "%"


@dataclass(slots=True)
class EngineResult:
    """Return value of an engine call (FR-2.1)."""

    brief: ValuationBrief
    derivation: list[DerivationStep] = field(default_factory=list)
    sensitivities: list[Sensitivity] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
