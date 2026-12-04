"""Market-family engines: trading comparables and precedent transactions (PRD A3)."""

from __future__ import annotations

import statistics

from app.engines.base import Engine
from app.engines.inputs import Assumptions, EngineError, InputBundle
from app.schemas.brief import DerivationStep, EngineResult, ValuationBrief


class TradingCompsEngine(Engine):
    """Median peer multiple applied to the subject's metric (PRD A3, market family)."""

    method = "trading_comps"
    family = "market"
    label = "Trading Comparables"
    value_basis = "enterprise"
    required_categories = ("financial_facts", "market_data")

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        if not bundle.peers and not bundle.forecast.get("peer_median_exit_multiple"):
            return (
                "hard gate: no peer set and no industry multiple available — "
                "build the peer set or store a Damodaran industry average"
            )
        if bundle.fact("revenue", 0.0) in (None, 0.0) and bundle.fact("ebitda", 0.0) in (None, 0.0):
            return "hard gate: no metric to multiply"
        return None

    def gate_reason(self, bundle: InputBundle, assumptions: Assumptions) -> str:
        return self.hard_gate(bundle, assumptions) or ""

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        metric_name = bundle.forecast.get("comps_metric", "ev_ebitda")
        multiples = [
            float(peer[metric_name])
            for peer in bundle.peers
            if peer.get(metric_name) not in (None, 0)
        ]
        peer_basis = "peer set"
        if not multiples:
            # No real peer set: fall back to the industry average from the
            # stored reference dataset, and say so in the diagnostics.
            industry_multiple = bundle.forecast.get("peer_median_exit_multiple")
            if not industry_multiple:
                raise EngineError(
                    code="MISSING_INPUT",
                    message=f"no peers carry the '{metric_name}' multiple",
                    field=metric_name,
                )
            multiples = [float(industry_multiple)]
            peer_basis = "industry average (Damodaran)"

        if peer_basis != "peer set":
            peer_basis_label = peer_basis
        else:
            peer_basis_label = f"{len(multiples)} peers"
        median = statistics.median(multiples)
        low = statistics.quantiles(multiples, n=4)[0] if len(multiples) > 3 else min(multiples)
        high = statistics.quantiles(multiples, n=4)[2] if len(multiples) > 3 else max(multiples)

        subject_metric = (
            bundle.fact("ebitda") if metric_name == "ev_ebitda" else bundle.fact("revenue")
        )
        if subject_metric is None:
            subject_metric = bundle.fact("revenue")
        if subject_metric is None:
            raise EngineError(
                code="MISSING_INPUT", message="subject metric is missing", field=metric_name
            )

        point = median * subject_metric
        quantiles = {
            "p10": low * subject_metric,
            "p25": (median + (low - median) * 0.5) * subject_metric,
            "p50": point,
            "p75": (median + (high - median) * 0.5) * subject_metric,
            "p90": high * subject_metric,
        }

        derivation = [
            DerivationStep(
                label="Peer multiple",
                formula=f"median({metric_name})",
                substituted=", ".join(f"{m:.1f}x" for m in multiples),
                result=median,
            ),
            DerivationStep(
                label="Enterprise value",
                formula=f"EV = median multiple × {metric_name}",
                substituted=f"{median:.2f} × {subject_metric:,.0f}",
                result=point,
            ),
        ]

        brief = ValuationBrief(
            method=self.method,
            family="market",
            value_basis="enterprise",
            point=point,
            quantiles=quantiles,
            currency=assumptions.currency,
            applicable=True,
            diagnostics={
                "metric": metric_name,
                "peer_median_multiple": median,
                "peer_low": low,
                "peer_high": high,
                "peer_count": len(multiples),
                "peer_basis": peer_basis_label,
            },
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(brief=brief, derivation=derivation)


class PrecedentTransactionsEngine(TradingCompsEngine):
    """Precedent-transaction multiples (PRD A3, market family)."""

    method = "precedent_txns"
    label = "Precedent Transactions"

    def hard_gate(self, bundle: InputBundle, assumptions: Assumptions) -> str | None:
        transactions = bundle.forecast.get("precedent_transactions") or []
        if not transactions:
            return "hard gate: no precedent transactions available (manual enrichment queue empty)"
        return None

    def run(self, bundle: InputBundle, assumptions: Assumptions) -> EngineResult:
        transactions = bundle.forecast.get("precedent_transactions") or []
        metric_name = bundle.forecast.get("comps_metric", "ev_ebitda")
        multiples = [
            float(t[metric_name]) for t in transactions if t.get(metric_name) not in (None, 0)
        ]
        if not multiples:
            raise EngineError(
                code="MISSING_INPUT",
                message=f"no precedent carries the '{metric_name}' multiple",
                field=metric_name,
            )
        median = statistics.median(multiples)
        subject_metric = (
            bundle.fact("ebitda") if metric_name == "ev_ebitda" else bundle.fact("revenue")
        )
        if subject_metric is None:
            raise EngineError(
                code="MISSING_INPUT", message="subject metric missing", field=metric_name
            )
        point = median * subject_metric
        derivation = [
            DerivationStep(
                label="Precedent multiple",
                formula=f"median({metric_name}) over {len(multiples)} deals",
                substituted=", ".join(f"{m:.1f}x" for m in multiples),
                result=median,
            ),
            DerivationStep(
                label="Enterprise value",
                formula=f"EV = median multiple × {metric_name}",
                substituted=f"{median:.2f} × {subject_metric:,.0f}",
                result=point,
            ),
        ]
        brief = ValuationBrief(
            method=self.method,
            family="market",
            value_basis="enterprise",
            point=point,
            quantiles={
                "p10": min(multiples) * subject_metric,
                "p25": statistics.quantiles(multiples, n=4)[0] * subject_metric
                if len(multiples) > 3
                else min(multiples) * subject_metric,
                "p50": point,
                "p75": statistics.quantiles(multiples, n=4)[2] * subject_metric
                if len(multiples) > 3
                else max(multiples) * subject_metric,
                "p90": max(multiples) * subject_metric,
            },
            currency=assumptions.currency,
            applicable=True,
            diagnostics={"metric": metric_name, "deal_count": len(multiples)},
            assumptions=assumptions.payload(),
            provenance=bundle.provenance_tokens(),
        )
        return EngineResult(brief=brief, derivation=derivation)
