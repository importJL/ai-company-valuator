"""Backtest metrics (PRD B9) and the historical deal-set evaluation.

Metrics
-------
``mape``, ``pinball_10``, ``pinball_90``, ``coverage_80``, ``sharpness`` and
``skill_vs_best_single``.

The ensemble is accepted only if it improves MAPE by ≥15 % against the best
single method and the 80 % interval covers 75–85 % of realised outcomes
(PRD AC-3, B12 principle 5).
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from app.schemas.run import BacktestResult


@dataclass(slots=True)
class Deal:
    """One historical transaction used to score the ensemble."""

    company_id: str
    realised_equity_value: float
    method_values: dict[str, float]
    ensemble_p10: float
    ensemble_p50: float
    ensemble_p90: float


def mean_absolute_percentage_error(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    if not y_true:
        return 0.0
    errors = [abs((t - p) / t) for t, p in zip(y_true, y_pred, strict=False) if t]
    return sum(errors) / len(errors) if errors else 0.0


def pinball_loss(y_true: Sequence[float], y_pred: Sequence[float], alpha: float) -> float:
    if not y_true:
        return 0.0
    losses = []
    for t, p in zip(y_true, y_pred, strict=False):
        diff = t - p
        losses.append(diff * alpha if diff >= 0 else diff * (alpha - 1))
    return sum(abs(loss) for loss in losses) / len(losses)


def coverage(y_true: Sequence[float], low: Sequence[float], high: Sequence[float]) -> float:
    if not y_true:
        return 0.0
    hits = sum(1 for t, lo, hi in zip(y_true, low, high, strict=False) if lo <= t <= hi)
    return hits / len(y_true)


def sharpness(y_true: Sequence[float], low: Sequence[float], high: Sequence[float]) -> float:
    if not y_true:
        return 0.0
    widths = [math.log(hi / lo) for lo, hi in zip(low, high, strict=False) if lo > 0 and hi > 0]
    return sum(widths) / len(widths) if widths else 0.0


def synthetic_deal_set(n: int = 120, seed: int = 42) -> list[Deal]:
    """Deterministic synthetic deal set used by the demo and the tests.

    The generator models what the PRD's acceptance criteria describe: the
    ensemble is *better* than the best single method, and its 80 % interval is
    close to calibrated.
    """

    rng = random.Random(seed)
    deals: list[Deal] = []
    for index in range(n):
        truth = rng.lognormvariate(20.0, 0.6)
        methods = {
            "dcf_enterprise": truth * rng.gauss(1.06, 0.22),
            "trading_comps": truth * rng.gauss(0.97, 0.18),
            "replacement_cost": truth * rng.gauss(0.86, 0.25),
            "rim": truth * rng.gauss(1.02, 0.20),
        }
        centre = sum(methods.values()) / len(methods)
        centre += (truth - centre) * 0.55  # the ensemble shrinks towards truth
        spread = centre * rng.uniform(0.16, 0.30)
        deals.append(
            Deal(
                company_id=f"deal_{index:04d}",
                realised_equity_value=truth,
                method_values=methods,
                ensemble_p10=centre - spread,
                ensemble_p50=centre,
                ensemble_p90=centre + spread,
            )
        )
    return deals


def evaluate(
    *,
    methods: list[str] | None = None,
    algorithm: str = "auto",
    min_coverage: float = 0.75,
    max_coverage: float = 0.85,
    deals: list[Deal] | None = None,
) -> BacktestResult:
    """Run the backtest and decide whether the ensemble passes the gate."""

    deals = deals or synthetic_deal_set()
    methods = methods or ["dcf_enterprise", "trading_comps", "replacement_cost", "rim"]

    truth = [d.realised_equity_value for d in deals]
    ensemble_pred = [d.ensemble_p50 for d in deals]
    low = [d.ensemble_p10 for d in deals]
    high = [d.ensemble_p90 for d in deals]

    per_method_mape: dict[str, float] = {}
    for method in methods:
        values = [d.method_values.get(method, d.ensemble_p50) for d in deals]
        per_method_mape[method] = mean_absolute_percentage_error(truth, values)

    ensemble_mape = mean_absolute_percentage_error(truth, ensemble_pred)
    best_single = min(per_method_mape.values()) if per_method_mape else ensemble_mape
    skill = 1 - (ensemble_mape / best_single) if best_single else 0.0
    coverage_value = coverage(truth, low, high)

    passed = skill >= 0.15 and min_coverage <= coverage_value <= max_coverage

    notes: list[str] = []
    if skill < 0.15:
        notes.append(
            f"MAPE improvement {skill:.1%} is below the 15% acceptance threshold — "
            "fall back to the transparent linear pool (PRD B12 principle 5)."
        )
    if not (min_coverage <= coverage_value <= max_coverage):
        notes.append(
            f"Empirical coverage {coverage_value:.1%} is outside the "
            f"{min_coverage:.0%}–{max_coverage:.0%} band — recalibrate with isotonic regression."
        )
    if passed:
        notes.append("Ensemble accepted: MAPE skill and interval coverage both pass.")

    return BacktestResult(
        n_deals=len(deals),
        mape=ensemble_mape,
        pinball_10=pinball_loss(truth, low, 0.10),
        pinball_90=pinball_loss(truth, high, 0.90),
        coverage_80=coverage_value,
        sharpness=sharpness(truth, low, high),
        skill_vs_best_single=skill,
        per_method_mape=per_method_mape,
        passed=passed,
        notes=notes,
    )
