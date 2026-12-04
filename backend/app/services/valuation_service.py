"""Valuation service — the orchestration between the three layers.

``hydrate → engines → reconcile`` is exactly the PRD B10 pipeline, expressed as
one service so the API layer stays thin and the whole flow is testable without
HTTP.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from typing import Any

from app.assumptions.library import resolve_assumptions
from app.audit import RunStore, build_audit_record
from app.data.cache import CacheManager
from app.data.cascade import CascadeResolver
from app.data.enrichment import EnrichmentQueue
from app.data.provenance import dataset_version, inputs_hash
from app.data.ratelimit import RateLimitGovernor
from app.data.registry import Registry, get_registry
from app.engines.base import EngineError
from app.engines.bridge import EquityBridge
from app.engines.inputs import Assumptions, Fact, InputBundle
from app.engines.registry import ENGINE_REGISTRY, METHOD_SPECS
from app.ensemble.reconciler import HolisticResult, RunContext, holistic_valuation
from app.schemas.brief import EngineResult, ValuationBrief
from app.schemas.provenance import ConfidenceFlag, Provenance, SourceAttempt
from app.schemas.run import (
    AssumptionSet,
    EngineDetail,
    FootballField,
    FootballFieldEntry,
    ValuationRun,
)

logger = logging.getLogger("valor.service")

#: Mapping from the normalised EDGAR fact names to the engine input names.
FACT_ALIASES: dict[str, str] = {
    "revenue": "revenue",
    "cost_of_revenue": "cost_of_revenue",
    "gross_profit": "gross_profit",
    "operating_income": "operating_income",
    "net_income": "net_income",
    "total_assets": "total_assets",
    "current_assets": "current_assets",
    "total_liabilities": "total_liabilities",
    "current_liabilities": "current_liabilities",
    "equity": "equity",
    "cash": "cash",
    "long_term_debt": "long_term_debt",
    "current_debt": "current_debt",
    "capex": "capex",
    "cfo": "cfo",
    "d_and_a": "d_and_a",
    "sbc": "sbc",
    "shares_outstanding": "shares_outstanding",
    "diluted_shares": "diluted_shares",
    "minority_interest": "minority_interest",
    "preferred": "preferred",
    "goodwill": "goodwill",
    "intangibles": "intangibles",
    "interest_expense": "interest_expense",
    "tax_expense": "tax_expense",
    "pretax_income": "pretax_income",
    "eps_diluted": "eps_diluted",
    "total_debt": "total_debt",
}


class ValuationService:
    """Runs valuations end to end."""

    def __init__(
        self,
        registry: Registry | None = None,
        resolver: CascadeResolver | None = None,
        run_store: RunStore | None = None,
        storage=None,  # noqa: ANN001 - app.storage.repository.Storage
    ) -> None:
        self.registry = registry if registry is not None else get_registry()
        self.resolver = resolver or CascadeResolver(
            registry=self.registry,
            cache=CacheManager(),
            governor=RateLimitGovernor(),
            enrichment=EnrichmentQueue(),
        )
        self.run_store = run_store or RunStore()
        self.storage = storage

    # -- public API ------------------------------------------------------
    async def run_valuation(
        self,
        *,
        company_id: str,
        as_of: date,
        methods: list[str],
        assumptions: AssumptionSet | None = None,
        operator: str = "anonymous",
        seed: int = 42,
        algorithm: str = "auto",
        company: dict[str, Any] | None = None,
        facts: dict[str, float] | None = None,
        market: dict[str, float] | None = None,
        peers: list[dict[str, Any]] | None = None,
        forecast: dict[str, Any] | None = None,
        provenance: list[Provenance] | None = None,
        attempts: list[SourceAttempt] | None = None,
    ) -> tuple[
        ValuationRun,
        list[ValuationBrief],
        HolisticResult | None,
        list[Provenance],
        list[SourceAttempt],
    ]:
        """Execute the requested methods and reconcile them."""

        run_id = f"run_{uuid.uuid4().hex[:12]}"
        assumption_set = assumptions or AssumptionSet()
        engine_assumptions = self._build_assumptions(assumption_set, company or {}, seed)

        bundle = self._build_bundle(
            company_id=company_id,
            as_of=as_of,
            company=company or {},
            facts=facts or {},
            market=market or {},
            peers=peers or [],
            forecast=forecast or {},
            provenance=provenance or [],
        )

        briefs: list[ValuationBrief] = []
        details: dict[str, EngineDetail] = {}
        for method in methods:
            engine = ENGINE_REGISTRY.get(method)
            if engine is None:
                briefs.append(_unimplemented_brief(method, assumption_set))
                continue
            gate = engine.hard_gate(bundle, engine_assumptions)
            if gate:
                briefs.append(engine.excluded_brief(gate, engine_assumptions))
                continue
            try:
                result: EngineResult = engine.run(bundle, engine_assumptions)
                briefs.append(result.brief)
                details[method] = _engine_detail(method, engine.version, result)
            except EngineError as exc:
                logger.info("engine %s rejected: %s", method, exc.code)
                briefs.append(
                    engine.excluded_brief(f"input validation: {exc.message}", engine_assumptions)
                )
            except Exception as exc:  # noqa: BLE001 - never fail the whole run
                logger.exception("engine %s failed", method)
                briefs.append(engine.excluded_brief(f"engine error: {exc}", engine_assumptions))

        bridge = EquityBridge.from_bundle(bundle, engine_assumptions)

        context = RunContext(
            has_audited_filings=bundle.has_audited_filings,
            has_unaudited=bundle.has_unaudited,
            forecast_source=bundle.forecast_source,
            peer_count=len(bundle.peers),
            days_since_data=bundle.days_since_data,
            n_labeled=int((forecast or {}).get("n_labeled", 0)),
            nominal_gdp_growth=(forecast or {}).get("nominal_gdp_growth"),
            peer_median_exit_multiple=(forecast or {}).get("peer_median_exit_multiple"),
        )

        result = holistic_valuation(
            bundle=bundle,
            assumptions=engine_assumptions,
            briefs=briefs,
            bridge=bridge,
            context=context,
            algorithm=algorithm,
        )

        # The reconciler enriches the briefs with quality, applicability and
        # reliability — return those so the UI can show the final state.
        if result.briefs:
            briefs = result.briefs

        run = ValuationRun(
            id=run_id,
            company_id=company_id,
            company_name=(company or {}).get("name"),
            ticker=(company or {}).get("ticker"),
            as_of=as_of,
            assumption_set_id=assumption_set.id,
            engine_version="0.1.0",
            dataset_version=dataset_version(bundle.provenance),
            seed=engine_assumptions.seed,
            status=result.status,
            created_by=operator,
            inputs_hash=inputs_hash(
                {
                    "company_id": company_id,
                    "as_of": as_of.isoformat(),
                    "methods": methods,
                    "facts": {k: v.value for k, v in bundle.facts.items()},
                    "assumptions": engine_assumptions.payload(),
                }
            ),
            methods=methods,
        )

        self.run_store.save_run(run.model_dump(mode="json"))
        self.run_store.append_audit(
            build_audit_record(
                run_id=run_id,
                actor=operator,
                action="valuation.run",
                payload={
                    "run": run.model_dump(mode="json"),
                    "engine_versions": {
                        method: ENGINE_REGISTRY[method].version
                        for method in methods
                        if method in ENGINE_REGISTRY
                    },
                    "result": result.to_result().model_dump(mode="json"),
                },
                provenance=bundle.provenance,
                attempts=attempts or [],
            )
        )

        self.run_store.details[run_id] = details
        self.run_store.peers[run_id] = list(peers or [])
        return run, briefs, result, bundle.provenance, attempts or []

    # -- helpers ---------------------------------------------------------
    def _build_assumptions(
        self, assumption_set: AssumptionSet, company: dict[str, Any], seed: int
    ) -> Assumptions:
        """Merge the user's assumption set on top of the sector defaults.

        The sector default WACC / ERP / tax rate come from the versioned
        assumption library (PRD FR-5.2) so a run is reproducible even when the
        user overrides nothing.
        """

        defaults = resolve_assumptions(company.get("sector"), assumption_set.overrides)

        return Assumptions(
            wacc=assumption_set.wacc if assumption_set.wacc is not None else defaults["wacc"],
            cost_of_equity=assumption_set.cost_of_equity,
            risk_free_rate=(
                assumption_set.risk_free_rate
                if assumption_set.risk_free_rate is not None
                else defaults["risk_free_rate"]
            ),
            erp=defaults["erp"],
            beta=assumption_set.beta if assumption_set.beta is not None else defaults["beta"],
            tax_rate=(
                assumption_set.tax_rate
                if assumption_set.tax_rate is not None
                else defaults["tax_rate"]
            ),
            terminal_g=(
                assumption_set.terminal_g
                if assumption_set.terminal_g is not None
                else defaults["terminal_g"]
            ),
            seed=assumption_set.seed or seed,
            currency="USD",
            overrides=assumption_set.overrides or {},
        )

    def _build_bundle(
        self,
        *,
        company_id: str,
        as_of: date,
        company: dict[str, Any],
        facts: dict[str, float],
        market: dict[str, float],
        peers: list[dict[str, Any]],
        forecast: dict[str, Any],
        provenance: list[Provenance],
    ) -> InputBundle:
        bundle_facts: dict[str, Fact] = {}
        for name, value in facts.items():
            target = FACT_ALIASES.get(name, name)
            bundle_facts[target] = Fact(name=target, value=float(value))

        # Derived totals the engines expect.
        if "total_debt" not in bundle_facts:
            long_term = bundle_facts.get("long_term_debt")
            current = bundle_facts.get("current_debt")
            if long_term or current:
                bundle_facts["total_debt"] = Fact(
                    name="total_debt",
                    value=(long_term.value if long_term else 0.0)
                    + (current.value if current else 0.0),
                )
        # Some filers tag only the current and non-current liabilities; the
        # cost engines need the total.
        if "total_liabilities" not in bundle_facts:
            current_liabilities = bundle_facts.get("current_liabilities")
            noncurrent = bundle_facts.get("noncurrent_liabilities")
            if current_liabilities and noncurrent:
                bundle_facts["total_liabilities"] = Fact(
                    name="total_liabilities",
                    value=current_liabilities.value + noncurrent.value,
                )
        if "total_liabilities" not in bundle_facts:
            # Others tag no liabilities total at all — use the balance-sheet
            # identity: assets = liabilities + equity (including NCI).
            assets = bundle_facts.get("total_assets")
            equity_incl = bundle_facts.get("equity_incl_nci") or bundle_facts.get("equity")
            if assets and equity_incl:
                bundle_facts["total_liabilities"] = Fact(
                    name="total_liabilities", value=assets.value - equity_incl.value
                )

        if "ebitda" not in bundle_facts:
            operating = bundle_facts.get("operating_income")
            # Some filers tag only "depreciation"; fall back to it so the
            # comparables engine still has an EBITDA to multiply.
            d_and_a = bundle_facts.get("d_and_a") or bundle_facts.get("depreciation")
            if operating and d_and_a:
                bundle_facts["ebitda"] = Fact(name="ebitda", value=operating.value + d_and_a.value)

        bundle_market = {
            name: Fact(name=name, value=float(value)) for name, value in market.items()
        }

        return InputBundle(
            company_id=company_id,
            as_of=as_of,
            facts=bundle_facts,
            market=bundle_market,
            provenance=provenance,
            company=company,
            peers=peers,
            forecast=forecast,
            inputs_hash=inputs_hash(
                {
                    "facts": {k: v.value for k, v in bundle_facts.items()},
                    "market": {k: v.value for k, v in bundle_market.items()},
                }
            ),
            days_since_data=int(forecast.get("days_since_data", 0)),
            forecast_source=str(forecast.get("forecast_source", "none")),
            has_audited_filings=bool(forecast.get("has_audited_filings", False)),
            has_unaudited=bool(forecast.get("has_unaudited", False)),
            manual_overrides=list(forecast.get("manual_overrides", [])),
        )

    # -- database-backed bundles ------------------------------------------
    def bundle_from_database(
        self,
        company_id: str,
        as_of: date,
        *,
        forecast: dict[str, Any] | None = None,
    ) -> InputBundle | None:
        """Build an :class:`InputBundle` from the locally stored data.

        The facts come from the ``financial_facts`` table (one row per concept
        and period), the market inputs from ``market_inputs`` and the macro
        series from ``macro_series``. Returns ``None`` when the company is not
        in the database, so the caller can fall back.
        """

        storage = getattr(self, "storage", None)
        if storage is None:
            return None

        company = storage.companies.get(company_id)
        if company is None:
            return None

        latest = storage.facts.latest_by_concept(company_id)
        facts: dict[str, Fact] = {}
        for concept, row in latest.items():
            facts[concept] = Fact(
                name=concept,
                value=float(row["value"]) if row.get("value") is not None else 0.0,
                unit=row.get("unit"),
                period_end=row.get("period_end"),
                source_id=row.get("source_id"),
                version_hash=row.get("version_hash"),
            )

        market: dict[str, Fact] = {}
        for series_id, label in (
            ("price:AAPL", "price"),
            ("ust_10y", "risk_free_rate"),
            ("ust_5y", "risk_free_5y"),
        ):
            rows = storage.market.market_series(series_id, limit=1)
            if rows and rows[0].get("value") is not None:
                market[label] = Fact(
                    name=label,
                    value=float(rows[0]["value"]),
                    unit=rows[0].get("unit"),
                    source_id=rows[0].get("source_id"),
                    version_hash=rows[0].get("version_hash"),
                )

        provenance = [
            Provenance(
                source_id=row.get("source_id") or "database",
                category="financial_facts",
                retrieval_ts=row.get("retrieved_at") or datetime.now(UTC),
                as_of_date=row.get("period_end") or as_of,
                version_hash=row.get("version_hash") or "nohash",
                confidence=ConfidenceFlag.FRESH,
            )
            for row in list(latest.values())[:50]
        ]

        return InputBundle(
            company_id=company_id,
            as_of=as_of,
            facts=facts,
            market=market,
            provenance=provenance,
            company={
                "name": company.get("name"),
                "ticker": company.get("ticker"),
                "sector": company.get("sector"),
                "industry": company.get("industry"),
                "lifecycle_stage": company.get("lifecycle_stage"),
                "currency": company.get("currency"),
            },
            peers=[],
            forecast=forecast or {},
            days_since_data=0,
            forecast_source="none",
        )

    # -- charts ----------------------------------------------------------
    def football_field(
        self, run_id: str, briefs: list[ValuationBrief], result: HolisticResult | None
    ) -> FootballField:
        """PRD FR-3.4 — per-method low–high ranges plus the consolidated band."""

        entries: list[FootballFieldEntry] = []
        weights = result.method_weights if result else {}
        equity_map = {eb.brief.method: eb for eb in (result.equity_briefs if result else [])}
        for brief in briefs:
            equity_brief = equity_map.get(brief.method)
            if equity_brief is None:
                entries.append(
                    FootballFieldEntry(
                        method=brief.method,
                        family=brief.family,
                        low=0.0,
                        mid=0.0,
                        high=0.0,
                        point=0.0,
                        applicable=False,
                        exclusion_reason=brief.exclusion_reason,
                    )
                )
                continue
            quantiles = equity_brief.quantiles
            low = float(quantiles.get("p10", equity_brief.point))
            mid = float(quantiles.get("p50", equity_brief.point))
            high = float(quantiles.get("p90", equity_brief.point))
            entries.append(
                FootballFieldEntry(
                    method=brief.method,
                    family=brief.family,
                    low=low,
                    mid=mid,
                    high=high,
                    point=equity_brief.point,
                    applicable=brief.applicable,
                    exclusion_reason=brief.exclusion_reason,
                    weight=float(weights.get(brief.method, 0.0)),
                )
            )

        consolidated: dict[str, float] = {}
        per_share: dict[str, float] = {}
        if result:
            consolidated = {"p10": result.p10, "p50": result.p50, "p90": result.p90}
            per_share = dict(result.per_share)

        return FootballField(
            run_id=run_id, entries=entries, consolidated=consolidated, per_share=per_share
        )


def _engine_detail(method: str, version: str, result: EngineResult) -> EngineDetail:
    """Serialise the engine's derivation and sensitivities for the UI."""

    return EngineDetail(
        method=method,
        derivation=[
            {
                "label": step.label,
                "formula": step.formula,
                "substituted": step.substituted,
                "result": step.result,
                "note": step.note,
            }
            for step in result.derivation
        ],
        sensitivities=[
            {
                "driver": item.driver,
                "elasticity": item.elasticity,
                "value_at_base": item.value_at_base,
                "value_shocked": item.value_shocked,
                "unit": item.unit,
            }
            for item in result.sensitivities
        ],
        diagnostics=result.diagnostics,
        warnings=list(result.warnings),
        engine_version=version,
    )


def _unimplemented_brief(method: str, assumption_set: AssumptionSet) -> ValuationBrief:
    spec = METHOD_SPECS.get(method)
    label = spec.label if spec else method
    family = spec.family if spec else "income"
    return ValuationBrief(
        method=method,
        family=family,  # type: ignore[arg-type]
        value_basis=spec.value_basis if spec else "enterprise",  # type: ignore[arg-type]
        point=0.0,
        quantiles={},
        currency="USD",
        applicable=False,
        exclusion_reason=(
            f"method '{label}' is scheduled but not yet implemented (see the P-phase plan)"
        ),
        data_quality=0.0,
        applicability=0.0,
        diagnostics={},
        assumptions=assumption_set.model_dump(mode="json"),
        provenance=[],
    )
