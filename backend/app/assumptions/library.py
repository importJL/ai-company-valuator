"""Assumption library — versioned sector defaults (PRD FR-5.2, A7).

The library supplies the defaults that the engines fall back to when the user
does not override them: sector default WACC, ERP vintage, tax rate and terminal
growth. Every entry is versioned so a run can be reproduced against the exact
defaults it used.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SectorDefaults:
    """Default assumptions for one sector."""

    sector: str
    wacc: float
    risk_free_rate: float
    erp: float
    beta: float
    tax_rate: float
    terminal_g: float
    erp_vintage: str = "2026-01"
    version: int = 1

    def as_dict(self) -> dict[str, Any]:
        return {
            "sector": self.sector,
            "wacc": self.wacc,
            "risk_free_rate": self.risk_free_rate,
            "erp": self.erp,
            "beta": self.beta,
            "tax_rate": self.tax_rate,
            "terminal_g": self.terminal_g,
            "erp_vintage": self.erp_vintage,
            "version": self.version,
        }


#: Sector defaults. Values are the house view and must be reviewed each year
#: when the ERP vintage is refreshed (Damodaran, January).
SECTOR_DEFAULTS: dict[str, SectorDefaults] = {
    "Technology": SectorDefaults(
        sector="Technology",
        wacc=0.085,
        risk_free_rate=0.043,
        erp=0.050,
        beta=1.15,
        tax_rate=0.21,
        terminal_g=0.030,
    ),
    "Healthcare": SectorDefaults(
        sector="Healthcare",
        wacc=0.085,
        risk_free_rate=0.043,
        erp=0.048,
        beta=0.95,
        tax_rate=0.21,
        terminal_g=0.025,
    ),
    "Financial": SectorDefaults(
        sector="Financial",
        wacc=0.100,
        risk_free_rate=0.043,
        erp=0.050,
        beta=1.05,
        tax_rate=0.21,
        terminal_g=0.020,
    ),
    "Utility": SectorDefaults(
        sector="Utility",
        wacc=0.065,
        risk_free_rate=0.043,
        erp=0.042,
        beta=0.55,
        tax_rate=0.23,
        terminal_g=0.020,
    ),
    "Manufacturing": SectorDefaults(
        sector="Manufacturing",
        wacc=0.090,
        risk_free_rate=0.043,
        erp=0.048,
        beta=1.00,
        tax_rate=0.23,
        terminal_g=0.022,
    ),
    "Consumer": SectorDefaults(
        sector="Consumer",
        wacc=0.085,
        risk_free_rate=0.043,
        erp=0.047,
        beta=0.90,
        tax_rate=0.23,
        terminal_g=0.025,
    ),
}

GENERIC_DEFAULTS = SectorDefaults(
    sector="Generic",
    wacc=0.090,
    risk_free_rate=0.043,
    erp=0.048,
    beta=1.00,
    tax_rate=0.21,
    terminal_g=0.025,
)


def defaults_for(sector: str | None) -> SectorDefaults:
    """Sector defaults with a generic fallback."""

    if not sector:
        return GENERIC_DEFAULTS
    return SECTOR_DEFAULTS.get(sector, GENERIC_DEFAULTS)


def resolve_assumptions(
    sector: str | None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge the user's overrides on top of the sector defaults."""

    resolved = defaults_for(sector).as_dict()
    resolved.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return resolved
