# VALOR — Architecture

**Scope:** how the three layers (acquisition, calculation, consolidation) fit together, the
runtime topology, the request lifecycle and the rules that keep the layers independent.
The PRD's own framing is used throughout: *"VALOR solves this by separating three concerns:
data acquisition (cascading, cached), calculation (Python engines), and consolidation
(ensemble reconciler) — each independently testable."*

---

## 1. Runtime topology

```
┌──────────────────────────────────────────────────────────────────────┐
│ Browser — React 19 + Vite + TypeScript + Tailwind v4 + HeroUI v3    │
│  Frames: Dashboard · Inspector · Scenarios · Audit · Sources ·       │
│          Assumptions · Backtests                                     │
│  TanStack Query (server state) · Zustand (view state) · ECharts      │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ REST + WebSocket
┌───────────────────────────────▼──────────────────────────────────────┐
│ FastAPI (Pydantic v2, async)                                          │
│  /companies  /data  /valuations  /ensembles  /backtests  /runs/{id}/stream
│  /sources/{id}/sync  /sources/health  /data/stats  /data/companies  /datasets
│  api → ensemble → engines → data   (strictly downward)                │
└───────────────┬──────────────────────────────────┬───────────────────┘
                │                                  │
┌───────────────▼───────────────┐   ┌──────────────▼───────────────────┐
│ Calculation layer              │   │ Data layer                      │
│ engines.income / market /      │   │ Source Registry (YAML)          │
│   cost / hybrid / simulation / │   │ Cascade resolver + governor     │
│   emerging / digital / unit    │   │ Hot (Redis) · Warm (Redis) ·    │
│ numpy · scipy · statsmodels    │   │ Cold (DuckDB + Parquet)         │
│ Equity bridge (central)        │   │ Provenance + enrichment queue   │
└───────────────┬───────────────┘   └──────────────┬───────────────────┘
                │                                  │
                └──────────────┬───────────────────┘
                               │
                ┌──────────────▼───────────────────────────────────────┐
                │ Batch workers (Arq): EDGAR nightly, Damodaran annual, │
                │ Fama–French, World Bank, comps refresh, backtests     │
                └───────────────────────────────────────────────────────┘
```

**Statelessness.** The API tier holds no session state: every request carries its
`company_id`, `as_of` and assumption set, and every run is identified by a `run_id` that
resolves to an immutable record (NFR-5). Workers are interchangeable.

---

## 2. Layering rules

```
api  →  ensemble  →  engines  →  data
```

| Rule | Enforcement |
|---|---|
| `engines` must not import `api` or `ensemble` | review + `tests/test_layering.py` (import-lint) |
| `data` must not import `engines` | same |
| only `api` deals with HTTP request/response objects | engines speak in dataclasses |
| only `ensemble` may call `bridge.to_equity` | FR-2.5: the bridge is computed **once, centrally** |
| engines are pure | no I/O, no wall clock, no globals — determinism comes from the pinned seed |

The consequence is the PRD's testability requirement: the cascade can be exercised with a
stub extractor, an engine with a synthetic `InputBundle`, and the reconciler with a list of
briefs — none of which need a database or a network.

---

## 3. Request lifecycle — `POST /valuations`

```
1. parse & validate              api/routes.py
2. build the input bundle        services/valuation_service.py
      facts  ← cascade (or the caller's payload)
      market ← cascade
      peers  ← comps refresh
      each value carries a Provenance record   (FR-1.5)
3. build the assumptions          assumptions/library.py (sector defaults + overrides)
4. run each engine                engines/registry.py
      hard gate → excluded brief with a reason        (B2.1)
      else run → brief + derivation + sensitivities   (FR-2.1/2.2/2.3)
5. build the equity bridge        engines/bridge.py  (one central bridge)
6. reconcile                      ensemble/reconciler.py
      gating → quality → reliability → softmax weights
      winsorisation → engine selection → point + interval
      confidence → disagreement → narrative
7. persist the run + audit        audit.py
8. respond                       ValuationResponse
```

The **provenance of the run** is the concatenation of the provenance of every input, hashed
into `dataset_version`; the **inputs hash** covers the facts, market inputs and assumptions.
Together they make a run reproducible (NFR-3, AC-5).

---

## 4. Module map

| Module | Responsibility | PRD |
|---|---|---|
| `app/config.py` | env-driven settings, secret redaction | NFR-4 |
| `app/schemas/` | Pydantic contracts shared by API, engines and UI | B1, A8 |
| `app/data/registry.py` | YAML Source Registry + validation | FR-1.1 |
| `app/data/cascade.py` | priority cascade, fall-through, degradation | FR-1.2, FR-1.6 |
| `app/data/ratelimit.py` | token bucket, jittered backoff, circuit breaker | FR-1.6, FR-1.4 |
| `app/data/cache.py` | hot / warm / cold tiers | FR-1.3 |
| `app/data/provenance.py` | version hashes, confidence flags, guards | FR-1.5 |
| `app/data/enrichment.py` | manual review queue | FR-1.7 |
| `app/data/extractors/` | one parser per registry entry | FR-1.3 |
| `app/data/extractors/normalizers.py` | payload → A7 rows | FR-1.5 |
| `app/storage/schema.py` | the A7 DDL (DuckDB + Postgres variants) | A7 |
| `app/storage/database.py` | connection, transactions, table counts | A7 |
| `app/storage/repository.py` | typed repositories per table | A7 |
| `app/storage/cache_store.py` | the DuckDB-backed cache tiers | FR-1.3 |
| `app/ingest/pipeline.py` | fetch → normalise → store → record | FR-1.2 |
| `app/ingest/cli.py` | the operational entry point | FR-1.2 |
| `app/engines/base.py` | the engine contract | FR-2.1 |
| `app/engines/inputs.py` | `InputBundle`, `Assumptions`, validation gate | FR-2.2 |
| `app/engines/bridge.py` | EV→equity bridge, diluted shares | FR-2.5, FR-2.6, B2.3 |
| `app/engines/diagnostics.py` | TV share, implied exit multiple, elasticities | FR-2.3, FR-2.4 |
| `app/engines/registry.py` | method → engine map + coverage matrix | A3 |
| `app/ensemble/gating.py` | hard gates, applicability | B2 |
| `app/ensemble/quality.py` | data quality `q_m` | B3 |
| `app/ensemble/reliability.py` | reliability `s_m`, penalties, softmax | B4 |
| `app/ensemble/outliers.py` | winsorisation, dispersion, consensus | B5, B8 |
| `app/ensemble/pooling.py` | linear / geometric / BMA / stacking | B6 |
| `app/ensemble/reconcile.py` | point + interval selection | B7 |
| `app/ensemble/confidence.py` | confidence score + bands | B8 |
| `app/ensemble/narrative.py` | deterministic narrative | B8 |
| `app/ensemble/reconciler.py` | the Part B pipeline end to end | B10 |
| `app/backtest/metrics.py` | MAPE, pinball, coverage, sharpness | B9, FR-5.3 |
| `app/audit.py` | immutable run + audit records | FR-4.4 |
| `app/assumptions/library.py` | versioned sector defaults | FR-5.2 |

---

## 5. Cross-cutting concerns

| Concern | Where it lives | Notes |
|---|---|---|
| **Observability** | request-id middleware, structured logs, per-attempt latency | NFR-6 — OpenTelemetry spans and Prometheus metrics attach to the resolver's `_try_source` |
| **Security** | secrets from the environment only, `redact()` for logs | NFR-4 — no key ever reaches a log line or a provenance record |
| **Licensing** | `redistribute` flag on every source; export writers filter on it | NFR-7 — see [`SOURCE_REGISTRY.md`](./SOURCE_REGISTRY.md) |
| **Reproducibility** | seeded RNG, pinned versions, `inputs_hash`, `dataset_version` | NFR-3 — the nightly replay job re-runs the last 50 runs and diffs the output |
| **Rate limits** | one token bucket per source, shared across the deployment | FR-1.6 — the SEC cap (10 req/s) applies "regardless of the number of machines used" |
| **Degradation** | stale-serve, then manual queue | FR-1.6, FR-1.7 — the request never fails because an upstream source did |

---

## 6. Frontend architecture

See [`FRONTEND_ARCHITECTURE.md`](./FRONTEND_ARCHITECTURE.md) for the route map, the state
model, the frame inventory and the chart specifications.

---

## 7. Extension points

| To add… | Do this | No change needed in |
|---|---|---|
| a data source | one YAML entry + one extractor class | the cascade, the UI |
| a valuation method | one `Engine` subclass + one registry entry + a golden test | the ensemble, the UI |
| a report format | one writer in `app/export/` that filters on `redistribute` | the pipeline |
| a UI frame | one folder in `src/features/` + one route | the shell, the API client |
| a pooling algorithm | one function in `app/ensemble/pooling.py` returning a `PooledDistribution` | the reconciler |
