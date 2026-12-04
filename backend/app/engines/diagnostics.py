"""Terminal-value diagnostics and driver sensitivities (PRD FR-2.3, FR-2.4, B4.2).

* **FR-2.4** — terminal-value diagnostics: TV share of EV, implied exit multiple
  versus peer median, implied ``g`` versus nominal GDP growth; each emits a
  warning when it breaches a threshold.
* **FR-2.3** — every method emits ∂V/∂x elasticities for its top-5 drivers.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.schemas.brief import Sensitivity

TV_SHARE_WARNING = 0.80
EXIT_MULTIPLE_BAND = (0.5, 2.0)
IMPLIED_G_MULTIPLE = 1.5
DISPERSION_WARNING = 10.0


@dataclass(slots=True)
class TerminalDiagnostics:
    """Result of the terminal-value diagnostic pass."""

    tv_share: float | None = None
    implied_exit_multiple: float | None = None
    implied_g: float | None = None
    warnings: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []

    def as_dict(self) -> dict[str, Any]:
        return {
            "tv_share": self.tv_share,
            "implied_exit_multiple": self.implied_exit_multiple,
            "implied_g": self.implied_g,
        }


def terminal_diagnostics(
    *,
    pv_explicit: float,
    pv_terminal: float,
    terminal_value: float | None = None,
    terminal_ebitda: float | None = None,
    peer_median_exit_multiple: float | None = None,
    wacc: float | None = None,
    terminal_fcf: float | None = None,
    nominal_gdp_growth: float | None = None,
) -> TerminalDiagnostics:
    """Compute the PRD FR-2.4 diagnostics and their warnings."""

    diag = TerminalDiagnostics()
    enterprise_value = pv_explicit + pv_terminal
    if enterprise_value > 0:
        diag.tv_share = pv_terminal / enterprise_value
        if diag.tv_share > TV_SHARE_WARNING:
            diag.warnings.append(
                f"terminal value is {diag.tv_share:.0%} of enterprise value "
                f"(> {TV_SHARE_WARNING:.0%}) — headline is highly sensitive to terminal assumptions"
            )

    if terminal_value and terminal_ebitda:
        implied = terminal_value / terminal_ebitda
        diag.implied_exit_multiple = implied
        if peer_median_exit_multiple:
            low = peer_median_exit_multiple * EXIT_MULTIPLE_BAND[0]
            high = peer_median_exit_multiple * EXIT_MULTIPLE_BAND[1]
            if not (low <= implied <= high):
                diag.warnings.append(
                    f"implied exit multiple {implied:.1f}x is outside the "
                    f"{EXIT_MULTIPLE_BAND[0]:.1f}x–{EXIT_MULTIPLE_BAND[1]:.1f}x band around the "
                    f"peer median {peer_median_exit_multiple:.1f}x"
                )

    if terminal_fcf and pv_terminal and wacc:
        implied_g = (wacc * pv_terminal - terminal_fcf * (1 + wacc)) / (
            pv_terminal + terminal_fcf * (1 + wacc)
        )
        diag.implied_g = implied_g
        if nominal_gdp_growth and implied_g > IMPLIED_G_MULTIPLE * nominal_gdp_growth:
            diag.warnings.append(
                f"implied terminal growth {implied_g:.2%} exceeds "
                f"{IMPLIED_G_MULTIPLE}× nominal GDP growth ({nominal_gdp_growth:.2%})"
            )

    return diag


def dispersion_warning(p10: float | None, p90: float | None) -> str | None:
    """PRD B4.2: dispersion (P90/P10) above 10× is penalised."""

    if not p10 or not p90 or p10 <= 0:
        return None
    ratio = p90 / p10
    if ratio > DISPERSION_WARNING:
        return f"method dispersion P90/P10 = {ratio:.1f}× (>{DISPERSION_WARNING:.0f}×)"
    return None


def elasticities(
    base_value: float,
    drivers: dict[str, float],
    recompute: Callable[[dict[str, float]], float],
    *,
    shock: float = 0.05,
    top_n: int = 5,
) -> list[Sensitivity]:
    """Numerically compute ∂V/∂x for the top-``top_n`` drivers (PRD FR-2.3).

    ``drivers`` maps a driver name to its base value; ``recompute`` re-evaluates
    the method with an overridden driver map.
    """

    results: list[Sensitivity] = []
    for name, base in drivers.items():
        if base == 0:
            continue
        shocked = base * (1 + shock)
        try:
            new_value = recompute({**drivers, name: shocked})
        except Exception:  # noqa: BLE001 - a driver may be irrelevant for this method
            continue
        if base_value == 0:
            continue
        elasticity = (new_value - base_value) / base_value / shock
        results.append(
            Sensitivity(
                driver=name,
                elasticity=elasticity,
                value_at_base=base,
                value_shocked=shocked,
                unit="%",
            )
        )
    results.sort(key=lambda s: abs(s.elasticity), reverse=True)
    return results[:top_n]
