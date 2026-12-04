# VALOR — Valuation Analytics & Reconciliation Engine

An auditable, reproducible company-valuation platform: **cascading, provenanced data
acquisition**, **20+ pure valuation engines**, and a **statistically reconciled distribution**
instead of a single number.

Built from [`PRD.md`](./PRD.md) (Part A — product, Part B — consolidation algorithm).

| | |
|---|---|
| **Plan** | [`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) — workstreams, phases, gates, AC traceability |
| **Architecture** | [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) |
| **Data layer** | [`docs/DATA_LAYER.md`](./docs/DATA_LAYER.md) · **Sources** [`docs/SOURCE_REGISTRY.md`](./docs/SOURCE_REGISTRY.md) |
| **Ensemble** | [`docs/ENSEMBLE.md`](./docs/ENSEMBLE.md) |
| **API** | [`docs/API_CONTRACT.md`](./docs/API_CONTRACT.md) |
| **Frontend** | [`docs/FRONTEND_ARCHITECTURE.md`](./docs/FRONTEND_ARCHITECTURE.md) |
| **Decisions** | [`docs/DECISIONS.md`](./docs/DECISIONS.md) |

---

## Quick start

### Backend — FastAPI + Python 3.12

```bash
python3.12 -m venv .venv          # or: ~/.pyenv/versions/3.12.7/bin/python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cd backend && ../.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

* API docs: <http://127.0.0.1:8000/docs>
* Health: <http://127.0.0.1:8000/healthz>
* Tests: `cd backend && ../.venv/bin/python -m pytest` → **61 passing**

### Data layer — pull real data into the local database

```bash
cd backend
../.venv/bin/python -m app.ingest.cli list      # every source + its credential requirement
../.venv/bin/python -m app.ingest.cli sync      # fetch all 20 live sources and store them
../.venv/bin/python -m app.ingest.cli health    # success rate, p95 latency, staleness
../.venv/bin/python -m app.ingest.cli stats     # row counts per table
```

The database is a single DuckDB file (`backend/var/cold.duckdb`) holding the
PRD's A7 tables plus the persistent hot/warm/cold cache. See
[`docs/CREDENTIALS.md`](./docs/CREDENTIALS.md) for what each source needs.

### Real tickers

```bash
# resolve any ticker against the locally stored SEC ticker map
curl -X POST localhost:8000/companies/resolve -H 'content-type: application/json' \
     -d '{"query":"MSFT"}'

# download whatever is missing or stale, and report every input
curl -X POST localhost:8000/companies/MSFT/sync -H 'content-type: application/json' -d '{}'

# value it — the data is acquired first, then calculated on the stored facts
curl -X POST localhost:8000/valuations -H 'content-type: application/json' \
     -d '{"ticker":"MSFT"}'
```

A ticker VALOR has never seen is resolved from the SEC ticker map (refreshed on
demand), then its profile, facts and price are downloaded when missing or past
their TTL. Every input ends up in the **acquisition report** with a state
(`FRESH` / `STALE` / `MISSING` / `FAILED` / `SKIPPED`), the source, the age and
— when it went wrong — the reason.

### Frontend — React 19 + Vite + Tailwind v4 + HeroUI v3

```bash
cd frontend
pnpm install
pnpm dev            # http://localhost:5173 — proxies /api → http://127.0.0.1:8000
```

> Use a **locally installed Node** (e.g. `/opt/homebrew/bin/node`). The Node binary bundled
> with the DeepSeek Harness runtime is signed with a different team ID, which macOS refuses
> when loading Rollup's native module. See [`docs/DECISIONS.md`](./docs/DECISIONS.md) D-9.
>
> `frontend/pnpm-workspace.yaml` declares `allowBuilds: { esbuild: true }` — pnpm's v11+
> replacement for `onlyBuiltDependencies`. Without it, `pnpm install` exits non-zero with
> `ERR_PNPM_IGNORED_BUILDS`.

Build and type-check:

```bash
pnpm typecheck      # tsc -b
pnpm build          # tsc -b && vite build
```

---

## What is implemented

### Data acquisition (FR-1)

* **Source Registry** — a declarative YAML catalogue (`backend/app/data/sources.yaml`) with
  `id, category, access_method, endpoint, rate_limit, ttl_hot, ttl_warm, ttl_cold, license,
  priority` plus `redistribute` and `parser`; validated at load time.
* **Cascade resolver** — priority order, fall-through on `NotFound | RateLimited | Malformed |
  Stale`, every attempt logged with latency and outcome.
* **Hot / warm / cold tiers** — Redis (hot, warm) and DuckDB + Parquet (cold), with the TTL
  declared per source.
* **Provenance on every value** — `source_id, retrieval_ts, as_of_date, version_hash,
  confidence_flag`; the input builder refuses an un-provenanced number.
* **Rate-limit governor** — token bucket per source, exponential backoff with jitter, circuit
  breaker on repeated 403.
* **Degradation policy** — serve the cached value flagged `STALE` rather than failing.
* **Manual enrichment queue** — reviewer sign-off for precedent transactions, private
  financials and private ESG.
* **EDGAR bulk-first** — `companyfacts.zip` / `submissions.zip` nightly, per-CIK API only for
  post-rebuild filers, 10 req/s cap with a declared User-Agent.
* **Live extraction from all 28 registered endpoints** — credential-aware HTTP client
  (declared User-Agent, API keys in headers or query parameters), streaming with a byte cap
  for bulk archives, jittered backoff on 429/timeouts, a host failover for Yahoo, and
  normalisers that map every payload onto the A7 tables.
* **A local database** — one DuckDB file with the PRD's A7 schema (plus cache, health and
  dataset tables) and the same DDL generated for Postgres; the hot/warm/cold cache is
  backed by it, so a cached value survives a restart.

### Calculation (FR-2)

* Engine contract `(InputBundle, Assumptions) → EngineResult` — pure, deterministic, seeded.
* Implemented engines: **Enterprise DCF, Equity DCF, DDM, RIM/EVA, Trading Comps, Precedent
  Transactions, Book Value, Adjusted NAV, Replacement Cost, First Chicago, VC Method, Monte
  Carlo DCF** — 12 of the PRD's 35 matrix rows, with the rest declared and reported as
  *"scheduled but not yet implemented"* rather than silently missing.
* **Input validation gate** with structured error codes (`TERMINAL_G_GE_WACC`,
  `FCFF_WACC_MISMATCH`, `CLEAN_SURPLUS_VIOLATION`, `NON_POSITIVE_DENOMINATOR`, …).
* **Central EV→equity bridge** with distributional components and a fully diluted share count
  (treasury-stock method + convertibles + SAFE conversion).
* **Diagnostics** — TV share, implied exit multiple, implied `g`, and ∂V/∂x elasticities for
  the top-5 drivers.

### Consolidation (FR-3, Part B)

Hard gates with reasons · applicability priors · data-quality score · log-linear reliability
with the PRD's penalty table · winsorisation that shrinks rather than deletes · linear,
geometric, BMA and stacking pooling with the PRD's engine selection · weighted-median point
with a BMA-mixture interval · confidence and disagreement diagnostics · a deterministic
narrative · MAPE/pinball/coverage/sharpness backtesting with the acceptance gate.

### Reporting and UX (FR-4, FR-5)

Seven frames, all bound to the live API contract:

**Dashboard** (football field, distribution histogram, tornado, peer scatter, method table,
data-readiness panel, diagnostics) · **Method Inspector** (KaTeX formula with substituted numbers, step derivation,
input provenance) · **Scenario Studio** (bull/base/bear with probability weights) ·
**Audit Trail** (hashes, dataset versions, seed, engine versions, source-attempt log) ·
**Source Health** (live success rate, p95 latency, staleness, credential status, per-source
**Sync**) · **Data Catalog** (the local database, browsable) · **Assumption Library** ·
**Backtest Console**.

---

## Repository layout

```
ai-comp-valuation/
├── PRD.md                      the input document
├── IMPLEMENTATION_PLAN.md      the plan
├── docs/                       architecture, data layer, ensemble, API, frontend, decisions, sources
├── backend/
│   ├── app/
│   │   ├── api/                the A8 REST + WebSocket surface
│   │   ├── schemas/            Pydantic contracts (ValuationBrief, provenance, run, ensemble)
│   │   ├── data/               registry · cascade · cache · rate limit · provenance · extractors
│   │   ├── engines/            base · inputs · bridge · diagnostics · registry · 8 families
│   │   ├── ensemble/           gating · quality · reliability · outliers · pooling · reconcile
│   │   ├── assumptions/        versioned sector defaults
│   │   ├── backtest/           the B9 metrics
│   │   ├── services/           orchestration
│   │   └── main.py             the app factory
│   └── tests/                  61 tests
└── frontend/
    └── src/
        ├── components/          app shell + the shared UI kit
        ├── features/            one folder per frame
        ├── hooks/ lib/ stores/ types/
        └── styles/app.css       Tailwind v4 + HeroUI v3 theme tokens
```

---

## Verification status

| Check | Status |
|---|---|
| `pytest` (backend) | ✅ 106 passed |
| `tsc -b` (frontend) | ✅ no errors |
| `vite build` | ✅ built (1.6 MB / 514 kB gzipped) |
| Dev server + API proxy | ✅ `/api/valuations` returns briefs, ensemble and engine details |
| Live vendor endpoints | ✅ ~150 endpoints probed — see [`docs/SOURCE_REGISTRY.md`](./docs/SOURCE_REGISTRY.md) |

---

## Next steps (see the plan for the full roadmap)

1. **Sign off D-1** (React 19) or switch the frontend to HeroUI v2 + Tailwind v3 + React 18.
2. Implement the EDGAR bulk ingester against a live 2-CIK sample and measure the cascade
   success rate (P0 gate).
3. Fill the remaining engine families (cost, hybrid, digital, emerging, unit) against the
   registered contract.
4. Train the meta-learner on ≥ 200 labelled outcomes to enable stacking (P4).
