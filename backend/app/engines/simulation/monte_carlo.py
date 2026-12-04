"""Probabilistic engines: Monte Carlo DCF and scenario sensitivity (PRD A3, NFR-1).

The Monte Carlo engine is the only stochastic component in VALOR. It is seeded
from ``Assumptions.seed`` so the same ``run_id`` reproduces the same path set
bit-for-bit (PRD NFR-3 / AC-5). NFR-1 budget: 10 000 paths < 8 s.
"""

from __future__ import annotations

import math

from app.engines.base import Engine
from app.engines.inputs import Assumptions, EngineError, InputBundle, validate_dcf_consistency
from app.schemas.brief import DerivationStep, EngineResult, ValuationBrief


class MonteCarloDCFEngine(Engine):
    """Simulated FCFF paths discounted to enterprise value."""

    method = "monte_carlo_dcf"
    family = "simulation"
    label = "Monte Carlo DCF"
    value_basis = "enterprise"
    required_categories = ("financial_facts", "market_data")

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if bundle.fact("operating_income") is None and not bundle.forecast.get("fcff"):
            return "hard gate: no forecast base for the simulation"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        validate_dcf_consistency(bundle, assumptions, free_cash_flow_to_firm=True)
        import random

        paths = int(bundle.forecast.get("paths", 10_000))
        if paths <= 0:
            raise EngineError(
                code="INVALID_ASSUMPTION", message="paths must be positive", field="paths"
            )
        wacc = assumptions.effective_wacc()
        g = assumptions.terminal_g
        years = assumptions.forecast_years

        base_fcff = bundle.forecast.get("fcff")
        if not isinstance(base_fcff, (int, float)) or not base_fcff:
            ebit = bundle.fact("operating_income", 0.0) or 0.0
            tax = float(bundle.forecast.get("tax_rate", assumptions.tax_rate))
            base_fcff = (
                ebit * (1 - tax)
                + (bundle.fact("d_and_a", 0.0) or 0.0)
                - (bundle.fact("capex", 0.0) or 0.0)
            )
        base_fcff = float(base_fcff)

        growth_sigma = float(bundle.forecast.get("growth_sigma", 0.04))
        wacc_sigma = float(bundle.forecast.get("wacc_sigma", 0.01))
        fcff_sigma = float(bundle.forecast.get("fcff_sigma", 0.15))

        rng = random.Random(assumptions.seed)
        values: list[float] = []
        for _ in range(paths):
            path_wacc = max(wacc + rng.gauss(0.0, wacc_sigma), g + 0.005)
            path_growth = g + rng.gauss(0.0, growth_sigma * 0.5)
            path_growth = max(min(path_growth, 0.06), -0.02)
            pv = 0.0
            flow = base_fcff
            for t in range(1, years + 1):
                flow *= 1 + path_growth + rng.gauss(0.0, growth_sigma)
                pv += flow / ((1 + path_wacc) ** t)
            terminal_flow = flow * (1 + path_growth) * (1 + rng.gauss(0.0, fcff_sigma))
            terminal = terminal_flow * (1 + g) / (path_wacc - g)
            values.append(pv + terminal / ((1 + path_wacc) ** years))

        values.sort()
        quantiles = {
            "p10": _percentile(values, 0.10),
            "p25": _percentile(values, 0.25),
            "p50": _percentile(values, 0.50),
            "p75": _percentile(values, 0.75),
            "p90": _percentile(values, 0.90),
        }
        point = quantiles["p50"]
        diagnostics = {
            "paths": paths,
            "seed": assumptions.seed,
            "mean": sum(values) / len(values),
            "stdev": _stdev(values),
            "growth_sigma": growth_sigma,
            "wacc_sigma": wacc_sigma,
        }

        derivation = [
            DerivationStep(
                label="Simulation",
                formula=f"{paths:,} paths · seed {assumptions.seed}",
                substituted=(
                    f"FCFF₀={base_fcff:,.0f}, σ(g)={growth_sigma:.2%}, "
                    f"σ(WACC)={wacc_sigma:.2%}, σ(FCFF)={fcff_sigma:.0%}"
                ),
                result=point,
                note="median of the simulated enterprise values",
            )
        ]

        brief = ValuationBrief(
            method=self.method,
            family="simulation",
            value_basis="enterprise",
            point=point,
            quantiles=quantiles,
            currency=assumptions.currency,
            applicable=True,
            diagnostics=diagnostics,
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(brief=brief, derivation=derivation, diagnostics=diagnostics)


def _percentile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = q * (len(sorted_values) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[int(position)]
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def _stdev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(variance)
