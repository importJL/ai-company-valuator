# Product Requirements Document
## Project: **VALOR** — Valuation Analytics & Reconciliation Engine
**Version:** 1.0 · **Stack:** React 18 + Vite + TypeScript (frontend) · FastAPI + Python 3.12 logic engine · Postgres + DuckDB/Parquet (storage) · Redis (cache)
**Companion document:** Part B — Holistic Valuation Consolidation Algorithm

---

# PART A — PRODUCT REQUIREMENTS DOCUMENT

## A1. Purpose and problem statement

Valuation today is fragmented: analysts run DCF in Excel, pull multiples from one vendor, and reconcile by judgment. There is no auditable, reproducible system that (a) cascades across free public data sources with graceful fallback, (b) computes the full method matrix (income, market, cost, hybrid, probabilistic, ML, ESG, token), and (c) **statistically reconciles** method outputs into a defensible distribution rather than a single number.

VALOR solves this by separating three concerns: **data acquisition (cascading, cached), calculation (Python engines), and consolidation (ensemble reconciler)** — each independently testable.

## A2. Goals and non-goals

| Goals | Non-goals (v1) |
|---|---|
| Support 20+ valuation methods with formula-level transparency | Investment advice or trade recommendations |
| Cascade across ≥3 free sources per input category with provenance logging | Paid vendor data (Bloomberg, CapIQ) — interface reserved only |
| Real-time hot-path (<500 ms p95) for market inputs; batch for filings | Full M&A deal-room / VDR functionality |
| Produce an equity value **distribution** (P10/P50/P90) + per-share range | Multi-currency consolidation beyond spot FX |
| Reproducible: every output traceable to dataset version, seed, assumptions | Audited IFRS/GAAP financial statement preparation |
| Backtested ensemble that beats best single method on MAPE | Regulatory capital or tax valuation opinions |

**Personas:** (1) Equity research analyst — fast triangulation; (2) Private-company CFO — DCF + multiples + VC method; (3) VC/PE associate — First Chicago, VC method, SAFE conversion; (4) Academic/auditor — reproducibility and method comparison.

## A3. Scope — method coverage matrix

| Family | Methods in v1 | Engine module |
|---|---|---|
| Income | Capitalised earnings; Enterprise DCF; Equity DCF; DDM (Gordon, two-stage); RIM/EVA; AEG; APV | `engines.income` |
| Market | Trading comps; precedent transactions; LBO; sum-of-the-parts | `engines.market` |
| Cost/Asset | Book value; adjusted NAV; replacement cost; liquidation | `engines.cost` |
| Hybrid | Excess earnings; VC method; First Chicago; Merton; real options (BS + binomial); Berkus; Scorecard; Risk-factor summation | `engines.hybrid` |
| Probabilistic | Monte Carlo DCF; scenario/sensitivity | `engines.simulation` |
| New | ESG-integrated (rate + cash-flow adj.); ML valuation; fuzzy valuation | `engines.emerging` |
| Digital | Equation of exchange; NVT; token DCF; Metcalfe; SAFE conversion | `engines.digital` |
| Unit economics | CLV; human capital | `engines.unit` |

Every method returns a standard **Valuation Brief** object (schema in B1).

## A4. Functional requirements

### FR-1 Data acquisition layer
- **FR-1.1** A declarative **Source Registry** (YAML) defines each source: `id, category, access_method, endpoint, rate_limit, ttl_hot, ttl_warm, ttl_cold, license, priority`.
- **FR-1.2** Cascading resolver: for each input category, try sources in priority order; fall through on `NotFound | RateLimited | Malformed | Stale`. Log every attempt with latency and outcome.
- **FR-1.3** Hot/warm/cold routing per the earlier plan: hot = FRED/Treasury/DefiLlama/CoinGecko (TTL 60 s–1 h); warm = Yahoo/FMP peers & beta (TTL 5 min–24 h); cold = EDGAR bulk, Damodaran, Fama–French, World Bank (persistent, versioned).
- **FR-1.4** **EDGAR bulk-first ingestion**: nightly job pulls `companyfacts.zip` + `submissions.zip`; per-CIK API only for entities filed after last rebuild. Hard cap 10 req/s with declared User-Agent; circuit breaker on 403.
- **FR-1.5** Every stored value carries `source_id, retrieval_ts, as_of_date, version_hash, confidence_flag`. No un-provenanced number may enter a calculation.
- **FR-1.6** Rate-limit governor per source (token bucket), exponential backoff with jitter (`tenacity`), and a **degradation policy** that returns cached value flagged `STALE` rather than failing the request.
- **FR-1.7** Manual enrichment queue: precedent transactions, private-company statements, company ESG — queued as tasks with reviewer sign-off.

### FR-2 Calculation engines
- **FR-2.1** Each engine is a pure function: `(InputBundle, Assumptions) -> ValuationBrief`. Deterministic given a seed.
- **FR-2.2** Input validation gate: cash-flow/discount-rate consistency (FCFF↔WACC, FCFE↔r_e), \(g < WACC\), positive denominators, clean-surplus check for RIM. Fail fast with structured error codes.
- **FR-2.3** Sensitivity: every method emits ∂V/∂x elasticities for its top-5 drivers.
- **FR-2.4** Terminal-value diagnostics: TV share of EV, implied exit multiple vs peer median, implied \(g\) vs nominal GDP growth. Emit warnings.
- **FR-2.5** EV→equity bridge computed once, centrally: `EV − net debt − minority interest − preferred + non-operating assets − contingent liabilities`, with each component also distributional.
- **FR-2.6** Fully diluted share count via treasury-stock method + convertible/SAFE conversion modelling.

### FR-3 Consolidation engine (detailed in Part B)
- **FR-3.1** Accept N ≥ 1 briefs; produce a consolidated distribution and point estimate.
- **FR-3.2** Apply applicability gates and reliability priors before aggregation; excluded methods are reported with reason, never silently dropped.
- **FR-3.3** Output: `P10, P25, P50, P75, P90`, weighted mean, weighted median, geometric mean, effective number of methods, disagreement score, confidence score, and a plain-language reconciliation narrative.
- **FR-3.4** Football-field chart data structure (per-method low–high ranges) returned in the same payload.

### FR-4 Reporting and UX
- **FR-4.1** **Valuation Dashboard**: football field, distribution histogram, tornado sensitivity, peer scatter.
- **FR-4.2** **Method Inspector**: formula rendered (KaTeX) with substituted numbers, step-by-step derivation, input provenance tooltips (source + timestamp).
- **FR-4.3** **Scenario Studio**: bull/base/bear with probability weights, feeding First Chicago and Monte Carlo.
- **FR-4.4** **Audit Trail**: immutable run record (inputs hash, dataset versions, seed, engine versions, operator).
- **FR-4.5** Export: XLSX workbook, PDF memo, JSON brief.

### FR-5 Administration
- **FR-5.1** Source health dashboard (success rate, p95 latency, staleness).
- **FR-5.2** Assumption library: sector default WACC, ERP vintage, tax rates — editable, versioned.
- **FR-5.3** Backtest console: run ensemble vs realised outcomes on a historical deal set.

## A5. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | Hot-path p95 < 500 ms; warm p95 < 2 s; cold DCF run (cached data) < 3 s; Monte Carlo 10k paths < 8 s |
| NFR-2 | 99.5% availability for read endpoints; graceful stale-serve on upstream failure |
| NFR-3 | Full reproducibility: same `run_id` inputs → identical outputs (seeded RNG, pinned library versions) |
| NFR-4 | PII/secret hygiene: API keys in vault, never in logs; EDGAR User-Agent configurable |
| NFR-5 | Horizontal scale: stateless FastAPI workers; Celery/Arq workers for batch ingestion |
| NFR-6 | Observability: OpenTelemetry traces per source call; Prometheus metrics; structured JSON logs |
| NFR-7 | Licensing compliance: source license field enforced — `redistribute=false` sources excluded from exports |

## A6. Architecture

```
┌─────────────────────────────────────────────────────────────┐
│ React 18 + Vite + TS                                        │
│ TanStack Query · Zustand · AG Grid · ECharts · KaTeX        │
└──────────────────────────┬──────────────────────────────────┘
                           │ REST + WebSocket (progress)
┌──────────────────────────▼──────────────────────────────────┐
│ FastAPI (Pydantic v2, async)                                │
│  /companies  /data  /valuations  /ensembles  /backtests     │
└───────┬──────────────────────────────┬──────────────────────┘
        │                              │
┌───────▼──────────────┐   ┌───────────▼─────────────────────┐
│ Data Layer           │   │ Calculation Layer               │
│ Source Registry      │   │ engines.income/market/cost/...  │
│ Cascade Resolver     │   │ numpy, scipy, pandas, statsmodels│
│ Rate-limit Governor  │   │ numpy-financial, pyxirr, QuantLib│
│ Redis (hot/warm TTL) │   │ PyMC (optional Bayesian)         │
│ Postgres (provenance)│   │ scikit-learn, LightGBM (meta)    │
│ DuckDB+Parquet (cold)│   │ ensemble.reconciler              │
└───────┬──────────────┘   └───────────┬─────────────────────┘
        │                              │
┌───────▼──────────────────────────────▼──────────────────────┐
│ Batch workers (Arq): EDGAR nightly, Damodaran annual,       │
│ Fama–French, World Bank, comps refresh, backtest jobs       │
└─────────────────────────────────────────────────────────────┘
```

## A7. Data model (core tables)

```sql
companies(id, cik, lei, ticker, name, sector, lifecycle_stage, currency)
securities(id, company_id, class, shares_out, liquidation_pref, conversion_terms)
financial_facts(id, company_id, concept, value, unit, period_start, period_end,
                form_type, accession_no, source_id, retrieved_at, version_hash)
market_inputs(id, series_id, as_of, value, source_id, retrieved_at, ttl_class)
source_attempts(id, run_id, source_id, category, status, latency_ms, error_code)
assumption_sets(id, company_id, wacc, erp_vintage, tax_rate, terminal_g, seed, version)
valuation_runs(id, company_id, assumption_set_id, engine_version, dataset_version,
               seed, status, created_by, created_at)
valuation_briefs(id, run_id, method, point, p10, p25, p50, p75, p90,
                 currency, applicable, exclusion_reason, reliability_score, payload_json)
ensembles(id, run_id, algorithm, weights_json, p10, p50, p90, confidence,
          disagreement, narrative)
audit_log(id, run_id, actor, action, payload_hash, ts)
```

## A8. API surface (representative)

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/companies/resolve` | Ticker/CIK/name → company + securities |
| `POST` | `/data/hydrate` | Trigger cascade for an input category; returns provenance |
| `GET` | `/data/provenance/{run_id}` | Full source-attempt log |
| `POST` | `/valuations` | Run one or many methods → briefs |
| `POST` | `/ensembles` | Consolidate briefs (Part B) |
| `GET` | `/valuations/{run_id}/football-field` | Chart payload |
| `POST` | `/backtests` | Historical validation job |
| `WS` | `/runs/{run_id}/stream` | Progress events |

`POST /valuations` body sketch:
```json
{
  "company_id": "c_123",
  "as_of": "2026-12-02",
  "methods": ["dcf_enterprise", "rim", "trading_comps", "precedent_txns",
              "first_chicago", "replacement_cost"],
  "assumptions": {"wacc": null, "terminal_g": 0.025, "erp_vintage": "2026-01"},
  "simulation": {"enabled": true, "paths": 10000, "seed": 42},
  "ensemble": {"algorithm": "auto"}
}
```

## A9. Acceptance criteria

| # | Criterion |
|---|---|
| AC-1 | For any U.S. public company with a 10-K, all income/market/cost methods compute without manual input |
| AC-2 | Cascade succeeds for ≥95% of required inputs using free sources; failures enqueue manual tasks with reason |
| AC-3 | Ensemble backtest on ≥100 historical deals: MAPE improves ≥15% vs best single method; 80% interval achieves 75–85% empirical coverage |
| AC-4 | Every displayed number links to provenance within 2 clicks |
| AC-5 | Re-running identical `run_id` reproduces outputs bit-for-bit |
| AC-6 | Hot-path p95 <500 ms under 50 rps load test |

## A10. Roadmap

| Phase | Weeks | Deliverable |
|---|---|---|
| P0 | 1–3 | Source Registry + cascade resolver + FRED/EDGAR/Damodaran ingestion; Postgres/DuckDB |
| P1 | 4–7 | Income + market engines; EV bridge; football field UI |
| P2 | 8–10 | Cost/hybrid/digital engines; Monte Carlo; scenario studio |
| P3 | 11–13 | Ensemble reconciler (Part B), confidence scoring, audit trail |
| P4 | 14–16 | Meta-learner + backtest console; calibration |
| P5 | 17–18 | Export, admin, hardening, load test |

## A11. Risks

| Risk | Mitigation |
|---|---|
| EDGAR/CoinGecko rate-limit or ToS change | Bulk-first design; registry swap without code change; stale-serve fallback |
| XBRL tag inconsistency | Concept-mapping layer + manual overrides + validation report |
| Ensemble overfits small backtest set | Bayesian shrinkage; fallback to BMA when n < 200; monotonic constraints |
| Terminal value dominates | Hard warning + reliability penalty (see B4) |
| Users treat output as advice | Prominent disclaimer; ranges not points; method transparency |

---

# PART B — HOLISTIC VALUATION CONSOLIDATION ALGORITHM

## B1. The Valuation Brief (canonical object)

Every method emits:

```python
@dataclass
class ValuationBrief:
    method: str                    # "dcf_enterprise"
    family: str                    # income | market | cost | hybrid | emerging | digital
    value_basis: str               # "enterprise" | "equity" | "per_share"
    point: float
    quantiles: dict[str, float]    # {"p10","p25","p50","p75","p90"} in value_basis units
    currency: str
    applicable: bool
    exclusion_reason: str | None
    data_quality: float            # 0–1, see B3
    applicability: float           # 0–1, see B2
    diagnostics: dict              # tv_share, implied_exit_multiple, g_implied, ...
    assumptions: dict
    provenance: list[str]          # source_id@version hashes
```

**Normalisation rule:** all briefs are first converted to **equity value** via the central bridge (B2.3), then optionally to per-share.

## B2. Stage 1 — Applicability gating

### B2.1 Hard gates (exclude, log reason)
- Negative or non-normalised earnings → exclude P/E-based methods.
- \(g \ge WACC\) → exclude terminal-value-based method.
- Pre-revenue with no forecast → exclude DCF, RIM, multiples; permit VC/First Chicago/Scorecard/Berkus.
- Financial firms → exclude FCFF/WACC DCF (capital is inventory); permit DDM, RIM, P/B.
- Distressed (interest coverage < 1, negative equity) → downweight going-concern methods; include liquidation, Merton.

### B2.2 Applicability score \(a_m \in [0,1]\)
```python
LIFECYCLE_PRIOR = {
  # stage: {method_family: weight}
  "pre_revenue":  {"hybrid": 0.9, "digital": 0.8, "income": 0.1, "market": 0.3, "cost": 0.4},
  "early_growth": {"hybrid": 0.8, "income": 0.5, "market": 0.6, "cost": 0.3, "digital": 0.6},
  "growth":       {"income": 0.9, "market": 0.9, "hybrid": 0.5, "cost": 0.2},
  "mature":       {"income": 0.9, "market": 0.9, "cost": 0.4, "hybrid": 0.3},
  "declining":    {"income": 0.7, "market": 0.6, "cost": 0.7, "hybrid": 0.3},
  "distressed":   {"cost": 0.9, "income": 0.4, "market": 0.3, "hybrid": 0.2},
}
a_m = LIFECYCLE_PRIOR[stage][family] * sector_adjustment(method, sector) * asset_intensity_adjustment(method, company)
```

### B2.3 Equity bridge (applied per brief, distributionally)
```python
def to_equity(brief, bridge):
    if brief.value_basis == "enterprise":
        point = brief.point - bridge.net_debt_p50 - bridge.minority + bridge.non_operating
        q = {k: v - bridge.net_debt_q[k] - bridge.minority + bridge.non_operating
             for k, v in brief.quantiles.items()}
    elif brief.value_basis == "per_share":
        point, q = brief.point * bridge.diluted_shares, {k: v * bridge.diluted_shares for k, v in brief.quantiles.items()}
    else:
        point, q = brief.point, dict(brief.quantiles)
    return EquityBrief(brief, point, q)
```

## B3. Stage 2 — Data-quality score \(q_m\)

```python
def data_quality(brief, run):
    f_filing   = 1.0 if run.has_audited_filings else (0.7 if run.has_unaudited else 0.4)
    f_forecast = {"management":1.0,"analyst_consensus":0.85,"extrapolated":0.55,"none":0.2}[run.forecast_source]
    f_market   = 0.15 if run.peer_count < 3 else (0.6 if run.peer_count < 6 else 1.0)
    f_staleness= max(0.0, 1 - run.days_since_data / 365)
    f_prov     = 1.0 if all(p.verified for p in brief.provenance) else 0.6
    return np.prod([f_filing, f_forecast, f_market, f_staleness, f_prov]) ** (1/5)  # geometric mean
```

## B4. Stage 3 — Reliability prior and diagnostics penalties

### B4.1 Reliability score (log-linear)
\[
s_m = \ln a_m^{\alpha} + \ln q_m^{\beta} + \ln h_m^{\gamma} - \sum_k \pi_k
\]
with \(\alpha=1.0,\ \beta=0.8,\ \gamma=0.6\). \(h_m\) = historical out-of-sample accuracy (B8; default 0.7 when unknown).

### B4.2 Penalties \(\pi_k\) (subtracted from log-score)
| Diagnostic | Penalty |
|---|---|
| TV share of EV > 80% | 0.35 |
| Implied exit multiple outside [0.5×, 2×] peer median | 0.25 |
| Implied \(g\) > 1.5 × nominal GDP growth | 0.30 |
| Dispersion (P90/P10) > 10× | 0.20 |
| Assumption set differs from sector default by >2σ | 0.15 |
| Method requires manual override on >2 inputs | 0.20 |

### B4.3 Weights (softmax with temperature \(\gamma_w\))
\[
w_m = \frac{\exp(\gamma_w s_m)}{\sum_{j} \exp(\gamma_w s_j)}, \quad \gamma_w = 1.5 \text{ (default)}
\]
\(\gamma_w\) is tuned in backtest: higher ⇒ concentrate on the most reliable method; lower ⇒ broad consensus.

## B5. Stage 4 — Outlier handling

```python
def winsorize_log(values, w, k=1.5):
    x = np.log(np.maximum(values, 1e-9))
    med = weighted_median(x, w)
    mad = weighted_median(np.abs(x - med), w) * 1.4826
    lo, hi = med - k*mad, med + k*mad
    return np.exp(np.clip(x, lo, hi))   # keep, but shrink — do not delete
```
**Rule:** shrink, never drop, unless a hard gate (B2.1) already excluded the method — dropped methods must remain visible in the report with their reason.

## B6. Stage 5 — Aggregation: three parallel engines

### Engine 1 — Linear opinion pool (quantile averaging / Vincentization)
\[
\bar Q(p) = \sum_m w_m Q_m(p)
\]
Robust, interpretable, preserves the football-field geometry. Understates tails (no distribution beyond the range of inputs).

### Engine 2 — Log-space geometric pool
\[
\ln V_{agg} = \sum_m w_m \ln V_m \;\Rightarrow\; V_{agg} = \prod_m V_m^{w_m}
\]
Appropriate because valuations are positive and right-skewed. Use for **multiples-based** briefs, where an upward-biased arithmetic mean is a known error (harmonic mean of P/E is the theoretically correct aggregator). Distributional version: mixture of lognormals with parameters from each brief's quantiles.

### Engine 3 — Bayesian Model Averaging (BMA)
\[
w_m^{BMA} = \frac{\pi_m \mathcal{L}_m}{\sum_j \pi_j \mathcal{L}_j}
\]
with \(\pi_m\) = prior reliability \(\propto \exp(s_m)\) and \(\mathcal{L}_m = \exp(-\tfrac{1}{2}\text{BIC}_m)\) or, in practice, out-of-sample predictive likelihood. The posterior predictive distribution is the mixture:
\[
F_{agg}(x) = \sum_m w_m^{BMA} F_m(x)
\]
BMA naturally widens intervals when methods disagree (epistemic uncertainty) — a desirable property the linear pool lacks.

### Engine 4 — Supervised meta-learner (stacking), when ≥200 labelled outcomes exist
```python
# Features: per-method log-value, dispersion, data-quality vector,
#           sector one-hot, log revenue, lifecycle stage, TV share, leverage
X = build_features(briefs, company)
# Targets: log realised equity value (transaction price / 90-day VWAP post-round)
model = lgb.LGBMRegressor(objective="quantile", alpha=0.5, monotone_constraints=...)
q10 = lgb.LGBMRegressor(objective="quantile", alpha=0.10).fit(X, y)
q90 = lgb.LGBMRegressor(objective="quantile", alpha=0.90).fit(X, y)
```
Use **quantile regression forests / LightGBM quantile objective** so the meta-learner outputs calibrated P10/P50/P90 directly. Train with grouped cross-validation by company and time-based splits; enforce monotone constraints on method values where economically justified (a higher DCF must not lower the ensemble).

### Algorithm selection ("auto")
```python
def choose_engine(n_labeled, dispersion, method_mix):
    if n_labeled >= 200 and cv_score_ok:      return "stacking"
    if dispersion > 0.5 and len(briefs) >= 4: return "bma"       # disagreement → epistemic widening
    if all(b.family == "market" for b in briefs): return "geometric"
    return "linear_pool"
```

## B7. Stage 6 — Reconciliation and point selection

```python
def reconcile(briefs, weights):
    eq = [to_equity(b, bridge) for b in briefs if b.applicable]
    v  = winsorize_log(np.array([b.point for b in eq]), weights)
    w  = renormalise(weights)

    agg = {
        "weighted_mean":     np.average(v, weights=w),
        "weighted_median":   weighted_median(v, w),     # robust default
        "geometric_mean":    np.exp(np.average(np.log(v), weights=w)),
        "harmonic_mean":     np.average(v, weights=w, returned=False) if all_multiple_based else None,
    }
    # Point estimate: weighted median (robust to a single extreme method)
    point = agg["weighted_median"]
    # Interval: BMA mixture quantiles (handles epistemic spread)
    p10, p50, p90 = bma_quantiles(eq, w, [0.10, 0.50, 0.90])
    return point, (p10, p50, p90), agg
```

**Why weighted median for the point, BMA mixture for the interval:** the median is insensitive to one method blowing up from a bad terminal value; the mixture correctly reflects that *disagreement itself is uncertainty*.

## B8. Stage 7 — Confidence and disagreement diagnostics

```python
def confidence(eq, w, q):
    # (1) dispersion in log space
    D = np.sqrt(np.average((np.log(np.array([b.point for b in eq])) - np.log(q["p50"]))**2, weights=w))
    # (2) effective number of methods (Hill number)
    N_eff = 1 / np.sum(w**2)
    # (3) data completeness
    C_data = np.average([b.data_quality for b in eq], weights=w)
    # (4) consensus: overlap of P25–P75 intervals
    C_cons = interval_overlap_score(eq)
    score = (np.clip(1 - D/np.log(3), 0, 1) ** 0.4
             * np.clip(N_eff/4, 0, 1) ** 0.2
             * C_data ** 0.2
             * C_cons ** 0.2)
    return round(score, 3)
```
**Bands:** ≥0.75 High · 0.55–0.74 Moderate · 0.35–0.54 Low · <0.35 Indicative only.

**Disagreement narrative** is generated deterministically from the top-3 weight methods and their pairwise log-differences — e.g. "DCF (weight 0.41) exceeds trading comps (0.28) by 38%, driven by terminal growth of 3.1% vs peer-implied 1.8%."

## B9. Stage 8 — Calibration and backtesting loop

```python
metrics = {
  "mape":        mean_absolute_percentage_error(y_true, p50),
  "pinball_10":  pinball_loss(y_true, p10, 0.10),
  "pinball_90":  pinball_loss(y_true, p90, 0.90),
  "coverage_80": np.mean((y_true >= p10) & (y_true <= p90)),
  "sharpness":   np.mean(np.log(p90/p10)),   # want low, subject to coverage
  "skill_vs_best_single": 1 - mape_ensemble / min(mape_single_method)
}
```
**Tuning targets:** \(\gamma_w\) (weight temperature), \(\alpha,\beta,\gamma\) (reliability exponents), winsorization \(k\), and the engine-selection thresholds are fitted on a rolling 3-year window. Recalibrate intervals with **isotonic regression** on `coverage_80` if empirical coverage drifts outside 75–85%.

## B10. End-to-end pseudocode

```python
def holistic_valuation(company, as_of, methods, assumptions):
    bundle = data_layer.hydrate(company, as_of, required_by=methods)   # cascading, cached
    bridge = compute_bridge(bundle)                                    # net debt, dilution

    briefs = []
    for m in methods:
        engine = ENGINE_REGISTRY[m]
        if not engine.hard_gate(bundle): 
            briefs.append(ValuationBrief.excluded(m, engine.gate_reason(bundle))); continue
        briefs.append(engine.run(bundle, assumptions))

    briefs = [to_equity(b, bridge) for b in briefs]
    live   = [b for b in briefs if b.applicable]

    if not live:
        return HolisticResult(status="INSUFFICIENT_DATA", briefs=briefs)

    for b in live:
        b.data_quality  = data_quality(b, bundle)
        b.applicability = applicability(b, company)
        b.reliability   = reliability(b, alpha=1.0, beta=0.8, gamma=0.6)

    w = softmax([b.reliability for b in live], temperature=1.5)
    w = adjust_for_diagnostics(w, live)                 # B4.2 penalties

    engine = choose_engine(n_labeled=backtest.n, dispersion=disp(live), mix=live)
    point, (p10,p50,p90), aggregates = reconcile(live, w, engine)
    conf   = confidence(live, w, {"p50": p50})
    narr   = build_narrative(live, w, aggregates)

    return HolisticResult(
        point=point, p10=p10, p50=p50, p90=p90,
        per_share={k: v/bridge.diluted_shares for k,v in [("p10",p10),("p50",p50),("p90",p90)]},
        method_weights=dict(zip([b.method for b in live], w)),
        excluded=[(b.method, b.exclusion_reason) for b in briefs if not b.applicable],
        confidence=conf, disagreement=disp(live), engine=engine,
        narrative=narr, briefs=briefs, provenance=bundle.provenance_hash)
```

## B11. Worked illustrative output

| Method | Family | P10 | P50 | P90 | Weight | Applied? |
|---|---|---|---|---|---|---|
| Enterprise DCF | income | 1.42B | 1.78B | 2.21B | 0.34 | Yes (TV share 68%) |
| RIM/EVA | income | 1.51B | 1.72B | 1.95B | 0.18 | Yes |
| Trading comps | market | 1.20B | 1.55B | 1.90B | 0.27 | Yes |
| Precedent txns | market | 1.65B | 1.92B | 2.30B | 0.11 | Yes |
| Replacement cost | cost | 0.90B | 1.05B | 1.20B | 0.10 | Yes |
| DDM | income | — | — | — | — | **No** — no dividend history |
| VC method | hybrid | — | — | — | — | **No** — hard gate: post-revenue mature |

**Consolidated:** P10 = 1.31B · **P50 = 1.68B** · P90 = 2.08B · Weighted mean 1.66B · Geometric mean 1.64B · Confidence **0.71 (Moderate)** · Engine: BMA · Disagreement 0.21 (low-moderate).

*Narrative generated:* "Consensus centres on $1.68B equity value. The income family (weight 0.52) sits 7% above market evidence (0.38); the gap is driven by the DCF terminal growth of 2.8% versus the 2.1% implied by peer exit multiples. Cost approach (0.10) is retained only as a floor."

## B12. Design principles (non-negotiable)

1. **No silent exclusions** — every method either contributes or is reported with a reason.
2. **Shrink, don't delete** — outliers are winsorized, preserving their information.
3. **Disagreement is uncertainty** — the interval must widen when methods conflict; BMA enforces this.
4. **Point ≠ interval machinery** — robust median for the headline, mixture quantiles for the range.
5. **Calibration over elegance** — the ensemble is accepted only if backtested coverage and MAPE beat single-method baselines; otherwise it defaults to a transparent linear pool.
6. **Determinism** — seeded RNG, pinned versions, hash-stamped datasets; the same `run_id` must reproduce the same number years later.