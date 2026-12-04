# VALOR — Implementation Plan

**Project:** Valuation Analytics & Reconciliation Engine (VALOR)
**Source of truth:** [`PRD.md`](./PRD.md) — Part A (product) + Part B (consolidation algorithm)
**Plan version:** 1.0 · **Date:** 2026-12-03
**Status:** Approved for scaffold implementation (this commit delivers the P0/P1 skeleton end-to-end)

---

## 1. Executive summary

VALOR is split into three independently testable concerns, exactly as the PRD mandates:

| Concern | Backend package | Testable in isolation | PRD anchor |
|---|---|---|---|
| **Acquisition** (cascading, cached, provenanced) | `app/data` | yes — feed a fake source, assert the cascade | FR-1, FR-1.1–1.7 |
| **Calculation** (pure engine functions) | `app/engines` | yes — inject an `InputBundle`, assert the brief | FR-2, B1 |
| **Consolidation** (ensemble reconciler) | `app/ensemble` | yes — feed briefs, assert weights/quantiles | FR-3, Part B |

The delivery in this repository is a **runnable vertical slice**, not a stub:

* A FastAPI service that exposes the PRD's A8 API surface (`/companies`, `/data`, `/valuations`, `/ensembles`, `/backtests`, `WS /runs/{run_id}/stream`).
* A declarative **Source Registry** (YAML) + **cascade resolver** with fall-through, token-bucket rate limiting, degradation to `STALE`, and **provenance on every value** (FR-1.1, 1.2, 1.5, 1.6).
* An **engine registry** implementing the Part B `ValuationBrief` contract, a central **EV→equity bridge** (FR-2.5), a **hard-gate / applicability / data-quality / reliability** pipeline (B2, B3, B4), **winsorization** (B5), **three pooling engines + stacking** (B6), **weighted-median point + BMA-mixture interval** (B7), **confidence & disagreement** (B8) and a deterministic **narrative** generator.
* A React 19 + Vite + TypeScript + **Tailwind CSS v4 + HeroUI v3** frontend scaffold with **seven "frames"** (Dashboard, Method Inspector, Scenario Studio, Audit Trail, Source Health, Assumption Library, Backtest Console) wired to the live API contract, with football field, distribution histogram, tornado sensitivity, peer scatter, KaTeX derivation and provenance tooltips.

Everything is deterministic and seed-pinned (NFR-3), provenance-first (FR-1.5) and auditable (FR-4.4).

---

## 2. Validated technology decisions

Research was performed against the live vendor documentation and the npm registry, not memory. Full citations live in [`docs/DECISIONS.md`](./docs/DECISIONS.md).

| # | Decision | Verified fact | Consequence |
|---|---|---|---|
| **D-1** | **Frontend moves React 18 → React 19** | HeroUI v3 (`@heroui/react@3.2.8`) declares `peerDependencies: { react: ">=19.0.0", tailwindcss: ">=4.0.0" }`; the v3 quick-start page states *"Requirements: React 19+, Tailwind CSS v4"*. HeroUI v2 (`2.8.10`) is the last React-18-compatible line. | PRD §A3 header says "React 18 + Vite". We accept the deviation because the mandated UI library has no React-18 build. React 19 is backward compatible for every other dependency in the PRD, and v2 is an EOL line whose docs URL now serves v3. **Risk is contained**: only the frontend major moves; the API contract and backend are untouched. Flagged for sign-off. |
| **D-2** | **HeroUI v3 needs no Provider** | v3 quick-start: *"HeroUI v3 does not require a provider, so no wrapper component is needed."* v2 required `HeroUIProvider`. | The frontend root is just `QueryClientProvider` → `RouterProvider`. Dark mode uses the exported `useTheme` hook (plain-React path documented on the Dark Mode page). |
| **D-3** | **Tailwind v4 CSS-first config** | HeroUI v3 theming is built on Tailwind v4's `@theme` directive; the required CSS is exactly `@import "tailwindcss";` then `@import "@heroui/styles";` — **import order matters**. | No `tailwind.config.js`. We use `@tailwindcss/vite`. |
| **D-4** | **HeroUI v3 = compound components** | Card → `Card.Header/Card.Title/Card.Content/Card.Footer`; Table → `Table.ScrollContainer/Content/Header/Column/Body/Row/Cell`; Tabs → `Tabs.ListContainer/List/Tab/Panel`; Select → `Select.Trigger/Value/Indicator/Popover` + `ListBox`. | Frames are authored against the v3 compound API. A v2→v3 migration is not required because we start on v3. |
| **D-5** | **Semantic design tokens** | v3 theme bridge maps `--accent`, `--surface`, `--background`, `--foreground`, `--default`, `--muted`, `--success/warning/danger` (+`-soft`/`-foreground` variants) into Tailwind as `bg-surface`, `text-muted`, `bg-accent-soft`, `shadow-surface`… | The frontend never hard-codes hex values; all colour comes from HeroUI tokens so light/dark both work. |
| **D-6** | **Charts: ECharts core, hand-written React wrapper** | PRD names ECharts. `echarts-for-react` supports React 19 + ECharts 6, but a 40-line `useECharts` hook removes a dependency and gives us the resize/`setOption` discipline we want. | `echarts@6` only. |
| **D-7** | **Backend runtime: Python 3.12** | PRD requires 3.12; local toolchain has 3.12.7 (pyenv). | `.venv` pinned to 3.12.7; `pyproject.toml` requires `>=3.12,<3.13`. |
| **D-8** | **Zero paid data in v1** | Source licensing review (`docs/SOURCE_REGISTRY.md`) confirms every hot/warm/cold source used is free, but several forbid redistribution of *derived* data. | NFR-7 is implemented as a `redistribute` flag on each source; export code filters on it. |

---

## 3. Target repository architecture

```
ai-comp-valuation/
├── PRD.md                       # unchanged input document
├── IMPLEMENTATION_PLAN.md       # this file
├── docs/
│   ├── ARCHITECTURE.md          # runtime topology, request lifecycle, layering rules
│   ├── DATA_LAYER.md            # source registry schema, cascade state machine, provenance
│   ├── API_CONTRACT.md          # request/response shapes for every A8 endpoint
│   ├── ENSEMBLE.md              # Part B → code mapping, formula-by-formula
│   ├── FRONTEND_ARCHITECTURE.md # routes, frames, state, design tokens, chart specs
│   ├── SOURCE_REGISTRY.md       # validated free-source table + licensing notes
│   └── DECISIONS.md             # ADRs (incl. D-1 React 19 deviation)
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py              # FastAPI app factory, CORS, error handlers, WS
│   │   ├── config.py            # pydantic-settings (env-driven)
│   │   ├── schemas/             # pydantic v2 contracts (shared with FE via OpenAPI)
│   │   │   ├── brief.py         # ValuationBrief / EquityBrief  (B1)
│   │   │   ├── provenance.py     # Provenance, SourceAttempt, confidence flags
│   │   │   ├── run.py           # ValuationRun, AssumptionSet, FootballField
│   │   │   └── api.py           # request/response envelopes
│   │   ├── data/                # ACQUISITION
│   │   │   ├── registry.py      # YAML Source Registry loader + validation
│   │   │   ├── sources.yaml     # the declarative registry (FR-1.1)
│   │   │   ├── cascade.py       # priority cascade + fall-through (FR-1.2)
│   │   │   ├── ratelimit.py     # token bucket + jittered backoff (FR-1.6)
│   │   │   ├── cache.py         # hot/warm/cold tiers (Redis / DuckDB+Parquet)
│   │   │   ├── provenance.py    # version hashes, confidence flags (FR-1.5)
│   │   │   ├── extractor.py     # Source protocol + base HTTP client
│   │   │   ├── enrichment.py    # manual review queue (FR-1.7)
│   │   │   └── extractors/      # edgar.py, fred.py, treasury.py, market.py, …
│   │   ├── engines/             # CALCULATION  (pure functions)
│   │   │   ├── base.py          # Engine protocol, EngineResult, errors (FR-2.1/2.2)
│   │   │   ├── registry.py      # ENGINE_REGISTRY (A3 matrix)
│   │   │   ├── inputs.py        # InputBundle + Assumptions + validation gate
│   │   │   ├── bridge.py        # EV→equity bridge, distributionally (FR-2.5/2.6)
│   │   │   ├── diagnostics.py   # TV share, implied exit multiple, elasticities
│   │   │   ├── income/ market/ cost/ hybrid/ simulation/ emerging/ digital/ unit/
│   │   ├── ensemble/            # CONSOLIDATION (Part B)
│   │   │   ├── gating.py        # B2 hard gates + applicability
│   │   │   ├── quality.py       # B3 data quality
│   │   │   ├── reliability.py   # B4 log-linear score + penalties
│   │   │   ├── outliers.py      # B5 winsorize_log
│   │   │   ├── pooling.py       # B6 linear / geometric / BMA / stacking
│   │   │   ├── reconcile.py     # B7 point + interval
│   │   │   ├── confidence.py    # B8 confidence + disagreement
│   │   │   └── narrative.py     # B8 deterministic narrative
│   │   ├── api/                 # routers matching A8
│   │   └── audit.py             # immutable run records (FR-4.4)
│   └── tests/
└── frontend/
    ├── package.json  vite.config.ts  tsconfig*.json  index.html
    └── src/
        ├── main.tsx  App.tsx  styles/app.css
        ├── lib/       api client, query keys, formatters, ws client, echarts hook
        ├── types/     TypeScript mirror of the backend OpenAPI contract
        ├── stores/    zustand stores (run state, scenario draft, ui)
        ├── components/  app shell + shared UI atoms
        └── features/    one folder per frame
```

### Layering rules (enforced by review + a CI import-lint)

```
api → ensemble → engines → data → (no upward edges)
```

* `engines` may not import `api` or `ensemble`.
* `data` may not import `engines`.
* Only `api` touches HTTP request/response objects; engines speak in dataclasses.
* Only `ensemble` may call `bridge.to_equity`; engines must return briefs in their native basis (FR-2.5 — the bridge is computed **once, centrally**).

---

## 4. Workstreams

Each workstream lists modules, the PRD clauses it discharges, and an **exit criterion** that is objectively testable.

### WS-0 · Foundations & contracts (P0)

| Module | Contents | PRD |
|---|---|---|
| `app/schemas/*` | `ValuationBrief` (B1 verbatim), `EquityBrief`, `Provenance`, `SourceAttempt`, `ConfidenceFlag`, `AssumptionSet`, `ValuationRun`, `FootballField`, `EnsembleResult`, error envelope | B1, A8 |
| `app/config.py` | env-driven settings (DB DSN, Redis DSN, DuckDB path, EDGAR UA, API keys) with **no secrets in logs** (NFR-4) | NFR-4 |
| `app/main.py` | app factory, CORS allowlist, request-id middleware, structured JSON logging, `/healthz`, `/readyz` | NFR-2, NFR-6 |

**Exit:** `GET /openapi.json` renders every A8 endpoint with a stable schema; every response model validates.

### WS-1 · Data acquisition layer (P0)

**Design:** a *category* (e.g. `risk_free_rate`, `financial_facts`, `peer_multiples`) has an ordered list of *sources*. The resolver walks the list in `priority` order and returns the first success, recording every attempt.

```
resolve(category, request)
   └─ for source in registry.sources_for(category) ordered by priority
        ├─ governor.acquire(source.id)        # token bucket, FR-1.6
        ├─ cache.lookup(source, key)          # hot/warm tier hit → return FRESH
        ├─ extractor.fetch(source, key)       # httpx, timeout, UA
        │    ├─ NotFound    → next source
        │    ├─ RateLimited → next source (after backoff)
        │    ├─ Malformed   → next source
        │    └─ Stale       → next source
        ├─ cache.write(source, key, value, ttl_class)
        └─ provenance.attach(source_id, retrieval_ts, as_of_date, version_hash, confidence)
   └─ none succeeded → cache.serve_stale(...) flagged STALE   # degradation policy
   └─ still nothing    → enrichment.enqueue(category, reason)   # FR-1.7 manual queue
```

**Modules**

| Module | Contract | PRD |
|---|---|---|
| `data/registry.py` | `SourceRegistry.load(path) → Registry`; validates the YAML against a Pydantic model: `id, category, access_method, endpoint, rate_limit, ttl_hot, ttl_warm, ttl_cold, license, priority` + `redistribute`, `parser`, `ttl_class` | FR-1.1 |
| `data/cascade.py` | `CascadeResolver.resolve(category, key, ctx) → ResolvedValue`; `attempts: list[SourceAttempt]`; never raises on upstream failure | FR-1.2, NFR-2 |
| `data/ratelimit.py` | per-source token bucket; `tenacity`-style exponential backoff with jitter; circuit breaker on repeated 403 (EDGAR) | FR-1.4, FR-1.6 |
| `data/cache.py` | `CacheTier` protocol; `HotCache` (Redis, TTL from `ttl_hot`), `WarmCache` (Redis, `ttl_warm`), `ColdCache` (DuckDB + Parquet, versioned, `ttl_cold` = persistent) | FR-1.3 |
| `data/provenance.py` | `version_hash = sha256(canonical_json(payload))`; `ConfidenceFlag` ∈ {`FRESH`,`STALE`,`MANUAL`,`DERIVED`}; **no value enters a calculation without provenance** | FR-1.5 |
| `data/enrichment.py` | task queue rows for precedent transactions, private statements, ESG with reviewer sign-off | FR-1.7 |
| `data/extractors/edgar.py` | bulk-first `companyfacts.zip` + `submissions.zip` ingestion; per-CIK API only for entities filed after the last rebuild; 10 req/s cap; declared User-Agent; circuit breaker on 403 | FR-1.4 |
| `data/extractors/fred.py`, `treasury.py`, `market.py`, `macro.py`, `crypto.py` | category-specific parsers producing `ResolvedValue` | FR-1.3 |

**Exit:** a registry fixture with a failing primary source and a healthy secondary source resolves to the secondary, records two attempts (latency + outcome), and the resolved value carries `source_id/retrieval_ts/as_of_date/version_hash/confidence_flag`.

### WS-2 · Calculation engines (P1–P2)

**Engine contract (FR-2.1):** `Engine.run(bundle: InputBundle, assumptions: Assumptions) -> EngineResult`. Pure, deterministic, seeded.

```python
@dataclass(frozen=True)
class EngineResult:
    brief: ValuationBrief          # B1 shape
    derivation: list[DerivationStep]  # formula + substituted numbers (FR-4.2)
    sensitivities: list[Sensitivity]  # ∂V/∂x for top-5 drivers (FR-2.3)
    diagnostics: dict[str, float]     # tv_share, implied_exit_multiple, g_implied …
```

| Engine family | v1 methods | Module |
|---|---|---|
| Income | capitalised earnings, enterprise DCF, equity DCF, DDM (Gordon, two-stage), RIM/EVA, AEG, APV | `engines/income/` |
| Market | trading comps, precedent transactions, LBO, SOTP | `engines/market/` |
| Cost | book value, adjusted NAV, replacement cost, liquidation | `engines/cost/` |
| Hybrid | excess earnings, VC method, First Chicago, Merton, real options (BS + binomial), Berkus, scorecard, risk-factor summation | `engines/hybrid/` |
| Probabilistic | Monte Carlo DCF, scenario/sensitivity | `engines/simulation/` |
| New | ESG-integrated, ML valuation, fuzzy valuation | `engines/emerging/` |
| Digital | equation of exchange, NVT, token DCF, Metcalfe, SAFE conversion | `engines/digital/` |
| Unit econ | CLV, human capital | `engines/unit/` |

**Input validation gate (FR-2.2)** — `engines/inputs.py` raises structured `EngineError(code, message, field)`:
`FCFF_WACC_MISMATCH`, `FCFE_COST_OF_EQUITY_MISMATCH`, `TERMINAL_G_GE_WACC`, `NON_POSITIVE_DENOMINATOR`, `CLEAN_SURPLUS_VIOLATION`, `NEGATIVE_EARNINGS`, `MISSING_INPUT`.

**Bridge (FR-2.5/2.6)** — `engines/bridge.py`: `EV − net debt − minority interest − preferred + non-operating assets − contingent liabilities`, applied *distributionally* (bridge components carry their own quantiles), plus fully diluted share count via treasury-stock method and convertible/SAFE conversion modelling.

**Exit:** every registered engine has a golden test: given a fixed `InputBundle` and seed, the brief is byte-identical across two runs, and an out-of-domain input yields the documented error code (not a stack trace).

### WS-3 · Consolidation engine (P3) — Part B

Implemented exactly as written in Part B, stage by stage:

| Part B stage | Module | Key rule implemented |
|---|---|---|
| B2.1 hard gates | `ensemble/gating.py` | excludes are **reported with a reason**, never silently dropped |
| B2.2 applicability `a_m` | `ensemble/gating.py` | `LIFECYCLE_PRIOR[stage][family] × sector_adj × asset_intensity_adj` |
| B2.3 equity bridge | `engines/bridge.py` | distributionally; per-share conversion last |
| B3 data quality `q_m` | `ensemble/quality.py` | geometric mean of 5 factors |
| B4 reliability `s_m` | `ensemble/reliability.py` | `α=1.0, β=0.8, γ=0.6`, penalties π_k subtracted |
| B5 winsorization | `ensemble/outliers.py` | shrink, never delete |
| B6 pooling | `ensemble/pooling.py` | linear / geometric / BMA / stacking (LightGBM quantile, ≥200 labels) + `choose_engine` |
| B7 reconcile | `ensemble/reconcile.py` | point = weighted **median**; interval = **BMA mixture quantiles** |
| B8 confidence | `ensemble/confidence.py` | D, N_eff, C_data, C_cons → score + bands |
| B8 narrative | `ensemble/narrative.py` | deterministic, top-3 weights + pairwise log-diffs |
| B9 calibration | `ensemble/calibration.py` | MAPE, pinball, coverage_80, sharpness, skill_vs_best_single; isotonic recalibration |

**Exit:** the Part B §B11 worked example is reproduced as a unit test (P10 1.31B / P50 1.68B / P90 2.08B, confidence 0.71, engine BMA) — the fixture lives in `backend/tests/fixtures/b11_worked_example.json`.

### WS-4 · API surface (P1)

| Method | Path | Implementation | PRD |
|---|---|---|---|
| `POST` | `/companies/resolve` | ticker/CIK/name → company + securities (EDGAR ticker map, cached cold) | A8 |
| `POST` | `/data/hydrate` | trigger cascade for a category; returns provenance + attempts | A8, FR-1 |
| `GET` | `/data/provenance/{run_id}` | full source-attempt log | A8, FR-4.4 |
| `POST` | `/valuations` | run N methods → briefs (+ optional ensemble) | A8 |
| `POST` | `/ensembles` | consolidate briefs | A8, FR-3 |
| `GET` | `/valuations/{run_id}/football-field` | per-method low–high chart payload | A8, FR-3.4 |
| `POST` | `/backtests` | historical validation job | A8, FR-5.3 |
| `WS` | `/runs/{run_id}/stream` | progress events | A8 |
| `GET` | `/healthz`, `/readyz`, `/openapi.json` | ops | NFR-2 |

**Exit:** `POST /valuations` with `{"methods": ["dcf_enterprise","rim","trading_comps"]}` returns briefs + per-method provenance, and the same `run_id` re-run returns byte-identical output (NFR-3 / AC-5).

### WS-5 · Frontend scaffold & frames (P1–P5)

See [`docs/FRONTEND_ARCHITECTURE.md`](./docs/FRONTEND_ARCHITECTURE.md) for the full map. Summary:

| Route | Frame | PRD |
|---|---|---|
| `/` | **Valuation Dashboard** — football field, distribution histogram, tornado sensitivity, peer scatter, confidence band, method weights | FR-4.1 |
| `/inspector/:method` | **Method Inspector** — KaTeX formula + substituted numbers, step derivation, provenance tooltips | FR-4.2 |
| `/scenarios` | **Scenario Studio** — bull/base/bear with probability weights → First Chicago + Monte Carlo | FR-4.3 |
| `/audit` | **Audit Trail** — immutable run record: input hash, dataset versions, seed, engine versions, operator | FR-4.4 |
| `/sources` | **Source Health** — success rate, p95 latency, staleness, degradation state | FR-5.1 |
| `/assumptions` | **Assumption Library** — sector default WACC, ERP vintage, tax rates; editable + versioned | FR-5.2 |
| `/backtests` | **Backtest Console** — ensemble vs realised outcomes, coverage, MAPE | FR-5.3 |

**Design system rules (HeroUI v3, from the official design-principles page):**
1. *Semantic intent over visual style* — `variant="primary|secondary|tertiary|danger"`, never `solid|flat|bordered`.
2. *Composition over configuration* — use `Card.Header/Card.Title/…` parts, not mega-props.
3. *Progressive disclosure* — summary tile first, drill-down second.
4. *Predictable behaviour* — sizes `sm|md|lg` everywhere; `className` for every visual override.
5. *Type safety* — every frame is typed against the generated API contract.
6. *Separation of styles and logic* — colours come from HeroUI tokens (`bg-surface`, `text-muted`, `bg-accent-soft`), never literals.
7. *Complete customisation* — theme via CSS variables in `styles/app.css`.

**Exit:** `pnpm build` (tsc + vite) is green; each frame renders against the real API contract; light and dark themes both legible; no hard-coded hex colour outside `styles/app.css`.

### WS-9 · Live extraction & the local database (P0, implemented)

The PRD's FR-1 is only satisfied when real data actually lands somewhere durable. This
workstream turns the registry into a working pipeline and gives the platform its store.

| Module | Contents | PRD |
|---|---|---|
| `app/storage/schema.py` | the A7 DDL — DuckDB and Postgres variants, plus the cache, health, dataset and registry tables | A7 |
| `app/storage/database.py` | connection, transactions, table counts, JSON helpers | A7 |
| `app/storage/repository.py` | one repository per table: companies, facts, market inputs, macro series, reference datasets, attempts, cache, datasets, runs, registry | A7 |
| `app/storage/cache_store.py` | the DuckDB-backed hot/warm/cold cache tiers | FR-1.3 |
| `app/data/extractors/normalizers.py` | payload → A7 rows, one normaliser per parser | FR-1.5 |
| `app/ingest/pipeline.py` | fetch → credential check → cache → rate limit → normalise → store → record | FR-1.2, FR-1.6 |
| `app/ingest/cli.py` | `list`, `sync`, `bulk`, `stats`, `health`, `sql` | FR-1.2 |

**Credential handling.** The registry declares, per source, whether a credential is
required, which environment variable holds it and how it is transmitted (header, query
parameter, bearer). Secrets come from the environment only and never reach a log line or
a provenance record (NFR-4). A missing credential is a configuration answer, not a
network failure: the source is skipped with `CREDENTIAL_MISSING` and the cascade moves
on. The full list lives in [`docs/CREDENTIALS.md`](./docs/CREDENTIALS.md).

**Exit:** all 20 live sources ingest real data into the local database (verified — see
[`docs/DATA_LAYER.md`](./docs/DATA_LAYER.md)), the attempt log produces the FR-5.1
metrics, and a valuation runs end to end on stored facts rather than on a fixture.

### WS-10 · Real-ticker acquisition & calculation (P1, implemented)

The data layer is only useful if a valuation can be produced from it for **any**
company. This workstream closes the loop between the registry, the database and
the engines.

| Module | Contents | PRD |
|---|---|---|
| `app/services/company_service.py` | resolve a ticker, acquire what is missing or stale, build the bundle, report every input | FR-1.2, AC-1 |
| `app/engines/forecast.py` | the forecast derived from a company's own stored history | FR-2.1 |
| `app/data/sic.py` | SIC → industry mapping, so a company's industry (and its multiple) is known before every peer has a filing on file | FR-1.5 |
| `app/storage/schema.py` | the `data_acquisitions` ledger — one row per (company, input) with its state | FR-5.1 |

**The acquisition loop**

1. **Resolve** — the ticker is looked up in the stored SEC ticker map; an unknown
   ticker refreshes that map (when stale) and retries, so a company VALOR has
   never seen can still be pulled in.
2. **Acquire** — each input (company profile, financial facts, market quote,
   benchmark series) is compared with its TTL. Fresh inputs are not downloaded
   again; missing or stale ones are fetched. A failed download never raises: the
   input is marked `FAILED` with its reason, and the stored copy is served as
   `STALE` when there is one.
3. **Derive** — the forecast comes from the company's own history: the revenue
   CAGR, the operating margin, the effective tax rate, the capex and D&A
   ratios, and a free cash flow anchored on the cash flow statement
   (`CFO − capex + after-tax interest`). The discount rate is CAPM with the
   stored risk-free curve, the stored ERP vintage and a beta from the stored
   price history.
4. **Report** — the acquisition report lists every input with its state, source,
   age, row count and reason. The UI shows failures first.

**Exit:** a ticker that has never been seen resolves, downloads, calculates and
reports — verified end to end for MSFT, AAPL and KO.

### WS-6 · Reporting, export & admin (P4–P5)

| Module | Scope | PRD |
|---|---|---|
| `app/export/xlsx.py` | XLSX workbook: briefs, weights, football field, provenance | FR-4.5 |
| `app/export/pdf.py` | PDF memo (assumption set, per-method values, narrative, disclaimer) | FR-4.5 |
| `app/export/json.py` | JSON brief (canonical `HolisticResult`) | FR-4.5 |
| `app/export/filters.py` | **NFR-7 enforcement** — sources with `redistribute=false` are excluded from exports | NFR-7 |
| `app/admin/health.py` | per-source success rate, p95 latency, staleness | FR-5.1 |
| `app/admin/assumptions.py` | versioned assumption sets | FR-5.2 |

### WS-7 · Platform hardening (P5)

| Concern | Implementation | PRD |
|---|---|---|
| Observability | OpenTelemetry span per source call; Prometheus histograms; structured JSON logs with `run_id`/`source_id` | NFR-6 |
| Security | API keys read from env/vault, redacted in logs; configurable EDGAR User-Agent; PII minimisation | NFR-4 |
| Scale | stateless FastAPI workers; Arq/Celery workers for EDGAR nightly, Damodaran annual, FF, World Bank, comps refresh, backtests | NFR-5, A6 |
| Availability | stale-serve on upstream failure; readiness probe excludes degraded deps | NFR-2 |
| Load | k6 script for 50 rps hot path, p95 < 500 ms | AC-6 |

### WS-8 · Validation & calibration (P3–P4)

* Backtest harness over ≥100 historical deals (`app/backtest/`).
* Metrics per B9; isotonic recalibration when empirical `coverage_80` drifts outside 75–85 %.
* Acceptance gate: **MAPE improves ≥15 % vs the best single method** and 80 % interval coverage lands in 75–85 % (AC-3). If the gate fails, the engine falls back to the transparent linear pool (B12 principle 5).

---

## 5. Phasing, milestones and gates

Phases map 1:1 to PRD A10 but are expressed as *gates*, not calendar weeks — a phase exits when its gate passes, not when a date arrives.

| Phase | Scope | Gate (objective) | PRD |
|---|---|---|---|
| **P0** | Source Registry, cascade resolver, EDGAR/Treasury/World Bank/Damodaran/CoinGecko extraction, the local DuckDB store, Postgres + DuckDB | ≥95 % of required inputs resolve from ≥3 free sources per category; every value provenanced; registry is data-only (swap a source without code change); **all live sources ingest and store real data** | FR-1, AC-2 |
| **P1** | Income + market engines, EV bridge, football field UI | DCF/comps/RIM compute from EDGAR facts with no manual input; football field frame renders live data | FR-2.1–2.6, FR-4.1, AC-1 |
| **P2** | Cost/hybrid/digital engines, Monte Carlo, scenario studio | 20+ methods registered; Monte Carlo 10k paths < 8 s; scenario studio round-trips to First Chicago | A3, NFR-1 |
| **P3** | Ensemble reconciler, confidence, audit trail | Part B worked example reproduced exactly; every exclusion has a visible reason | B1–B8, B12 |
| **P4** | Meta-learner + backtest console + calibration | ≥200 labelled outcomes ⇒ stacking enabled; coverage 75–85 %; MAPE ≥15 % better than best single | FR-5.3, AC-3 |
| **P5** | Export, admin, hardening, load test | XLSX/PDF/JSON exports respect NFR-7; 50 rps hot path p95 < 500 ms | FR-4.5, FR-5, AC-6 |

---

## 6. Testing & validation strategy

| Level | Tool | What it proves | Gate |
|---|---|---|---|
| Unit | pytest | registry validation, cascade fall-through, winsorization, weighting math, bridge arithmetic | every commit |
| Property | hypothesis (P4) | winsorization never deletes; weights sum to 1; bridge is linear; quantiles monotone | every commit |
| Golden | pytest fixtures | Part B §B11 worked example; each engine's brief snapshot | every commit |
| Contract | Schemathesis / manual | OpenAPI response models match FE TypeScript types | every commit |
| Integration | pytest + testcontainers (P1) | Postgres + Redis + DuckDB round-trip; EDGAR bulk ingest on a 2-CIK sample | every PR |
| Backtest | `app/backtest` | MAPE / pinball / coverage vs single-method baselines | P4 gate |
| Load | k6 | 50 rps hot path p95 < 500 ms | P5 gate |
| UI | Vitest + Testing Library | frames render with fixture payloads; provenance link resolves in ≤2 clicks | P5 gate |

**Reproducibility (NFR-3 / AC-5):** every run stores `seed`, `engine_version`, `dataset_version` and `inputs_hash`. A replay with the same `run_id` re-derives the same numbers; a CI job re-runs the last 50 production runs nightly and diffs the outputs bit-for-bit.

---

## 7. Acceptance-criteria traceability

| AC | Where it is satisfied | Proof |
|---|---|---|
| AC-1 all income/market/cost methods compute for a 10-K filer | `engines/income`, `engines/market`, `engines/cost` + EDGAR extractor | integration test over 5 tickers |
| AC-2 cascade succeeds ≥95 % of inputs, failures enqueue manual tasks | `data/cascade.py` + `data/enrichment.py` | cascade replay over the required-input matrix |
| AC-3 backtest MAPE ≥15 % better; coverage 75–85 % | `app/backtest/` + `ensemble/calibration.py` | backtest report artefact |
| AC-4 every displayed number links to provenance in ≤2 clicks | `ProvenanceChip` + `ProvenanceDrawer` in the FE; `/data/provenance/{run_id}` | UI test: number → drawer → source URL |
| AC-5 identical `run_id` reproduces outputs | deterministic engines, seeded RNG, version hashes | nightly replay CI job |
| AC-6 hot path p95 < 500 ms at 50 rps | Redis hot tier, pre-warmed cache, sync/async I/O | k6 report |

---

## 8. Top risks and mitigations (beyond PRD A11)

| Risk | Impact | Mitigation in this plan |
|---|---|---|
| HeroUI v3 API churn (v3 is a ground-up rewrite) | rework in frames | all HeroUI usage isolated in `components/` + `features/**`; no deep imports; version pinned to `3.2.8`; migration guide kept in `docs/` |
| React 19 deviation rejected by stakeholders | frontend rework | D-1 is a single, reversible decision: pin `@heroui/react@2.8.10` + Tailwind v3 to return to React 18; no data-layer or API change required |
| Upstream ToS/licensing changes (EDGAR, Yahoo) | AC-2 regression | registry is data-only; `redistribute` + `license` enforced on export; stale-serve fallback |
| Ensemble overfits a small backtest set | AC-3 failure | Bayesian shrinkage; BMA fallback below 200 labels; monotone constraints on the meta-learner |
| Terminal value dominates | misleading headline | TV-share penalty (0.35) + hard warning surfaced in the Dashboard frame |
| Provenance gaps silently entering calculations | AC-4 failure | `InputBundle` refuses to construct without a provenance record per field |

---

## 9. Definition of Done (per workstream)

1. Code, tests and docs land together; the OpenAPI spec regenerates and the FE type mirrors are updated in the same PR.
2. Every new source appears in `sources.yaml` with `license` + `redistribute` — no hard-coded endpoints in Python.
3. Every new engine implements `Engine.run`, a hard gate, a `gate_reason`, and a golden test.
4. Every number rendered in the UI is traceable to a `Provenance` record within two interactions.
5. `pnpm build` (frontend) and `pytest` (backend) are green; `ruff`/`tsc` clean.
6. The relevant PRD clause is cited in the PR description.

---

## 10. Immediate next actions (post-scaffold)

1. Sign off **D-1** (React 19) or switch the frontend to HeroUI v2 + Tailwind v3 + React 18 — the scaffold is structured so this is a one-file change plus a component-API delta.
2. **Set `VALOR_EDGAR_USER_AGENT`** to a real contact address and schedule the nightly bulk job (`app.ingest.cli bulk --source edgar_companyfacts_bulk`) — the SEC archive is ~1.5 GB, so the cold tier needs the disk.
3. Move the cache tiers to Redis and the provenance/audit tables to Postgres in production; the schema and the repository interfaces already support it.
4. Give the comparables engine a **real peer set with prices**: the SEC's
   `submissions.zip` bulk archive (1.5 GB) carries the SIC code for every
   filer and can be read with HTTP range requests, so the peer universe could be
   indexed without downloading the whole archive. Until then the engine falls
   back to the SIC-mapped industry average and says so in its diagnostics.
5. Fill the remaining engine implementations against the registered contract, family by family.
