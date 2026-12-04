"""Deterministic reconciliation narrative (PRD B8, FR-3.3).

The narrative is generated from the top-3 weighted methods and their pairwise
log-differences — no randomness, so the same run always yields the same text
(PRD NFR-3).
"""

from __future__ import annotations

from typing import Any


def _fmt_money(value: float, currency: str = "USD") -> str:
    magnitude = abs(value)
    if magnitude >= 1e9:
        return f"{currency} {value / 1e9:.2f}B"
    if magnitude >= 1e6:
        return f"{currency} {value / 1e6:.1f}M"
    if magnitude >= 1e3:
        return f"{currency} {value / 1e3:.1f}K"
    return f"{currency} {value:,.0f}"


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def build_narrative(
    briefs: list[Any],
    weights: dict[str, float],
    point: float,
    p10: float,
    p90: float,
    *,
    currency: str = "USD",
    excluded: list[dict[str, str]] | None = None,
    confidence_score: float | None = None,
) -> str:
    """Build the plain-language reconciliation narrative."""

    if not briefs:
        return "No method produced an applicable valuation for this company."

    ranked = sorted(briefs, key=lambda b: weights.get(b.method, 0.0), reverse=True)
    top = ranked[:3]

    family_weights: dict[str, float] = {}
    for brief in briefs:
        family_weights[brief.family] = family_weights.get(brief.family, 0.0) + weights.get(
            brief.method, 0.0
        )
    leading_family = max(family_weights, key=lambda f: family_weights[f])

    sentences: list[str] = []
    sentences.append(
        f"Consensus centres on {_fmt_money(point, currency)} equity value "
        f"(80% interval {_fmt_money(p10, currency)}–{_fmt_money(p90, currency)})."
    )

    if len(top) >= 2:
        first, second = top[0], top[1]
        gap = _relative_gap(first.point, second.point)
        driver = _driver_explanation(first, second)
        sentences.append(
            f"{first.method} (weight {weights.get(first.method, 0.0):.2f}) "
            f"{'exceeds' if gap > 0 else 'is below'} {second.method} "
            f"({weights.get(second.method, 0.0):.2f}) by {abs(gap):.0%}"
            f"{driver}."
        )
    if len(top) >= 3:
        third = top[2]
        sentences.append(
            f"{third.method} contributes a further {weights.get(third.method, 0.0):.0%} of the "
            f"weight as a {third.family}-family cross-check."
        )

    sentences.append(
        f"The {leading_family} family carries {_pct(family_weights[leading_family])} of the "
        f"total weight."
    )

    if confidence_score is not None:
        band = (
            "High"
            if confidence_score >= 0.75
            else "Moderate"
            if confidence_score >= 0.55
            else "Low"
            if confidence_score >= 0.35
            else "Indicative only"
        )
        sentences.append(f"Confidence is {confidence_score:.2f} ({band}).")

    if excluded:
        reasons = ", ".join(f"{item['method']}" for item in excluded[:3])
        sentences.append(
            f"{len(excluded)} method(s) were excluded and remain visible in the report ({reasons})."
        )

    return " ".join(sentences)


def _relative_gap(a: float, b: float) -> float:
    if b == 0:
        return 0.0
    return (a - b) / abs(b)


def _driver_explanation(first: Any, second: Any) -> str:
    """Explain the gap from the diagnostics of the two leading methods."""

    first_diag = first.diagnostics or {}
    second_diag = second.diagnostics or {}
    first_g = first_diag.get("g_implied")
    second_g = second_diag.get("g_implied")
    if first_g is not None and second_g is not None:
        return f", driven by terminal growth of {first_g:.1%} vs {second_g:.1%}"
    first_tv = first_diag.get("tv_share")
    if first_tv is not None:
        return f", with a terminal value share of {float(first_tv):.0%}"
    return ""
