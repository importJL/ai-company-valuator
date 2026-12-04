"""Engine contract — every calculation engine is a pure function (PRD FR-2.1).

``(InputBundle, Assumptions) -> EngineResult`` and nothing else: no I/O, no
global state, no wall-clock reads. Determinism comes from the pinned seed in
``Assumptions`` and from the input hash carried by the bundle.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.engines.inputs import Assumptions, EngineError, InputBundle
from app.schemas.brief import EngineResult, ValuationBrief


class Engine(ABC):
    """Base class for every valuation method."""

    #: Stable method id used in briefs, weights and the API (PRD B1).
    method: str = "abstract"
    #: Method family, used by the applicability prior (PRD B2.2).
    family: str = "income"
    #: Human-readable name shown in the UI.
    label: str = "Abstract engine"
    #: Which valuation basis the engine natively produces.
    value_basis: str = "enterprise"
    #: Which input categories the engine needs (drives the cascade).
    required_categories: tuple[str, ...] = ()
    #: Engine semantic version — recorded on every run for reproducibility.
    version: str = "1.0.0"

    # -- gating ----------------------------------------------------------
    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        """Return a reason string when the method must be excluded, else ``None``.

        PRD B2.1: excluded methods are always reported with a reason — never
        silently dropped.
        """

        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        """Human-readable reason for the exclusion (used when ``hard_gate`` fires)."""

        return "hard gate: inputs not satisfied"

    # -- execution -------------------------------------------------------
    @abstractmethod
    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        """Compute the valuation. Must be deterministic given the seed."""

    # -- helpers ---------------------------------------------------------
    def excluded_brief(self, reason: str, assumptions: Assumptions) -> ValuationBrief:
        """Build the brief used when the method is gated out (PRD B2.1)."""

        return ValuationBrief(
            method=self.method,
            family=self.family,  # type: ignore[arg-type]
            value_basis=self.value_basis,  # type: ignore[arg-type]
            point=0.0,
            quantiles={},
            currency=assumptions.currency,
            applicable=False,
            exclusion_reason=reason,
            data_quality=0.0,
            applicability=0.0,
            diagnostics={},
            assumptions=assumptions.payload(),
            provenance=[],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "family": self.family,
            "label": self.label,
            "value_basis": self.value_basis,
            "version": self.version,
            "required_categories": list(self.required_categories),
        }


def require_positive(value: float, name: str) -> float:
    """Guard for denominators (PRD FR-2.2: *"positive denominators"*)."""

    if value <= 0:
        raise EngineError(
            code="NON_POSITIVE_DENOMINATOR",
            message=f"'{name}' must be strictly positive, got {value}",
            field=name,
        )
    return value
