# VALOR — Data Layer

The PRD's first functional requirement cluster: **acquisition**. This document specifies the
Source Registry schema, the cascade state machine, the cache tiers, the provenance contract
and the degradation policy.

---

## 1. Source Registry (FR-1.1)

A single YAML file — `backend/app/data/sources.yaml` — declares every upstream source. The
registry is **data only**: replacing a vendor is an edit to that file, never a code change
(PRD A11 risk mitigation).

```yaml
sources:
  - id: edgar_companyfacts_bulk          # unique, stable
    category: financial_facts             # the input category it satisfies
    access_method: bulk_zip               # http_json | http_csv | http_xml | bulk_zip |
                                           # xlsx_static | ftp_archive | manual_queue | paid_reserved
    endpoint: "https://…/{cik}.json"      # template; {key} or named parameters
    parser: edgar_companyfacts            # the extractor class
    rate_limit: { requests: 10, per_seconds: 1 }   # token bucket
    ttl_hot: 86400                        # seconds
    ttl_warm: 604800
    ttl_cold: 31536000
    ttl_class: cold                       # hot | warm | cold — the tier it is cached in
    license: "SEC public domain — …"      # SPDX-ish licence string (NFR-7)
    redistribute: true                    # may derived data appear in exports? (NFR-7)
    priority: 10                          # ascending — the cascade order
    enabled: true
    notes: "…"
```

### Validation rules (enforced at load time, `app/data/registry.py`)

| Rule | Error |
|---|---|
| `ttl_hot ≤ ttl_warm ≤ ttl_cold` | `ValueError` naming the source |
| unique `id` | `ValueError: duplicate source ids in registry: [...]` |
| `priority ≥ 0` | Pydantic validation error |
| `parser` resolves to a registered extractor | asserted by `tests/test_registry.py` |
| licence-blocked sources are not redistributable | asserted by `tests/test_registry.py` |

### Tier semantics (FR-1.3)

| Tier | Backed by | Typical TTL | Sources |
|---|---|---|---|
| **hot** | Redis | 60 s – 1 h | Treasury yield curve, CoinGecko, DefiLlama, Yahoo quotes |
| **warm** | Redis | 5 min – 24 h | peer multiples, beta, World Bank macro |
| **cold** | DuckDB + Parquet | persistent, versioned | SEC EDGAR bulk, Damodaran, Fama–French, World Bank annual |

---

## 2. The cascade (FR-1.2)

```
resolve(category, key)
│
├─ sources = registry.for_category(category)          # ordered by priority
│
└─ for source in sources:
   ├─ circuit breaker open?  → attempt SKIPPED, continue
   ├─ cache hit (fresh)?     → attempt SUCCESS (CACHED), return
   ├─ governor.acquire()     → token bucket, per source
   ├─ extractor.extract()
   │    ├─ SUCCESS            → cache write, provenance stamp, return
   │    ├─ NOT_FOUND          → next source
   │    ├─ RATE_LIMITED       → jittered backoff, up to 2 retries, then next source
   │    ├─ MALFORMED          → next source
   │    ├─ STALE              → next source
   │    └─ TIMEOUT / ERROR    → next source (403 also trips the breaker)
   │
   └─ all sources exhausted:
        ├─ stale cached value? → return it flagged STALE   (degradation policy, FR-1.6)
        └─ otherwise           → enqueue a manual task with a reason (FR-1.7)
```

Every attempt is logged with `source_id, category, status, latency_ms, error_code`, which is
what `/data/provenance/{run_id}` returns.

**The resolver never raises for an upstream failure.** The worst case is a `ResolvedValue`
with `value=None`, `manual_required=True` and a reason.

---

## 3. Rate limiting, backoff and the circuit breaker (FR-1.6, FR-1.4)

* **Token bucket per source** — capacity `rate_limit.requests`, refill
  `requests / rate_limit.per_seconds`. The bucket is process-local in the reference
  implementation; in a multi-worker deployment it moves to Redis so the limit applies to the
  whole deployment (the SEC's 10 req/s cap is explicitly "regardless of the number of
  machines used").
* **Exponential backoff with full jitter** — `random.uniform(0, min(cap, base·2^attempt))`,
  two retries per source before falling through.
* **Circuit breaker** — opens after 5 consecutive failures (in particular HTTP 403 from the
  SEC when the User-Agent is missing or wrong), with a 300 s cooldown. The resolver records
  the attempt as `SKIPPED / CIRCUIT_OPEN` so the reason is visible in the log.

---

## 4. Provenance (FR-1.5)

Every stored value carries:

| Field | Meaning |
|---|---|
| `source_id` | the registry entry that produced it |
| `category` | the input category it satisfies |
| `retrieval_ts` | UTC timestamp of the retrieval |
| `as_of_date` | the effective date of the underlying datum |
| `version_hash` | `sha256(canonical_json(payload))[:16]` — the dataset version stamp |
| `confidence` | `FRESH` · `STALE` · `CACHED` · `MANUAL` · `DERIVED` · `UNVERIFIED` |
| `ttl_class` | the tier it was cached in |
| `license` / `redistribute` | carried so exports can filter (NFR-7) |
| `url` | the canonical upstream URL |

`app/data/provenance.py` exposes `assert_provenanced()`, and the input-bundle builder calls
it: **no un-provenanced number may enter a calculation.** `UNVERIFIED` values are rejected
the same way.

The **dataset version** of a run is the hash of the sorted set of
`source_id@version_hash` tokens; the **inputs hash** covers the facts, market inputs and
assumptions. Together they satisfy NFR-3 and AC-5.

---

## 5. Degradation policy (FR-1.6)

| Situation | Behaviour |
|---|---|
| Upstream fails, fresh cache entry exists | serve the cached value, `confidence=CACHED` |
| Upstream fails, expired cache entry exists | serve it, `confidence=STALE` |
| Upstream fails, no cache entry | enqueue a manual task, return `manual_required=True` |

A stale value never fails the request — it is returned with a flag the UI surfaces.

---

## 6. Manual enrichment queue (FR-1.7)

Tasks are keyed by `(category, key)` so repeated failures do not pile up. Each task records
the reason, the run, the reviewer and the sign-off timestamp; a signed-off value enters the
pipeline with `confidence=MANUAL`.

Data that genuinely cannot be sourced free (and therefore always lives in this queue):
precedent-transaction details, private-company financial statements, private ESG scores,
comps-set curation and crypto vesting schedules. See
[`SOURCE_REGISTRY.md`](./SOURCE_REGISTRY.md#c-manual-enrichment-queue).

---

## 7. EDGAR bulk-first ingestion (FR-1.4)

1. The nightly job downloads `companyfacts.zip` and `submissions.zip` into the cold tier and
   records the dataset version.
2. Entities that filed **after** the last rebuild are fetched per CIK from
   `data.sec.gov/api/xbrl/companyfacts/CIK##########.json`.
3. Traffic is capped at 10 req/s with a declared User-Agent (`VALOR_EDGAR_USER_AGENT`);
   repeated 403 opens the circuit breaker.
4. The XBRL tag inconsistency risk is handled by the concept-mapping layer
   (`app/data/extractors/edgar.py::CONCEPT_MAP`), which maps ~35 us-gaap/dei concepts onto the
   normalised fact names the engines consume. Unmapped concepts are reported, not silently
   ignored, so the validation report can flag gaps.

---

## 8. Extractor contract

```python
class SourceExtractor(Protocol):
    name: str
    async def extract(self, source: SourceSpec, key: str) -> ExtractOutcome: ...
```

`ExtractOutcome` carries `status, value, as_of_date, unit, http_status, error_code, detail,
latency_ms, retries`. The HTTP base class owns timeouts, the User-Agent, status-code mapping
and latency measurement; a subclass only implements `parse()`.

`OfflineExtractor` serves fixtures through the identical path, so the whole cascade —
priority, attempts, provenance, degradation — is exercised in tests without a network.

---

## 9. Adding a source — checklist

1. Add the entry to `sources.yaml` (id, category, access method, endpoint, rate limit, TTLs,
   licence, `redistribute`, priority).
2. Implement the extractor (or reuse an existing one with a new `parser` name) and register it
   in `app/data/extractors/__init__.py::PARSERS`.
3. Decide the licence flag from [`SOURCE_REGISTRY.md`](./SOURCE_REGISTRY.md) — when in doubt,
   `redistribute: false`.
4. Add a test: the source appears in the registry, the parser resolves, and a cascade over
   that category resolves it.

---

## 10. The local database

The PRD's A6 topology puts **Postgres** on the provenance/audit tables and
**DuckDB + Parquet** behind the cold tier. Locally, a single DuckDB file plays
all three roles, so the application code is identical in both deployments:

```
backend/var/cold.duckdb      # the local database (tables + cache + artefacts)
backend/var/data/<source>/   # streamed bulk archives
```

The schema is the PRD's A7 model, extended with the tables a cache and an
operations console need:

| Table | Purpose | PRD |
|---|---|---|
| `companies`, `securities` | the resolved entity and its share classes | A7 |
| `financial_facts` | one row per **concept × period**, with form type and accession number | A7 |
| `market_inputs` | prices, yield curves, FX, crypto, DeFi | A7 |
| `macro_series` | World Bank indicators and carbon intensity | new |
| `reference_datasets` | ERP, industry betas, country risk, multiples, factors, ESG | new |
| `source_attempts` | every fetch attempt with latency and outcome | A7 |
| `source_health` | the per-source rollup behind FR-5.1 | new |
| `source_registry` | a queryable snapshot of `sources.yaml` | new |
| `cache_entries` | the persistent hot/warm/cold cache with TTLs | new |
| `datasets` | the cold-tier artefact registry (bulk downloads) | new |
| `valuation_runs`, `valuation_briefs`, `ensembles`, `audit_log` | the run records | A7 |
| `assumption_sets` | the versioned assumption library | A7 |

`Database.postgres_ddl()` emits the production DDL for the same model, so the
schema does not fork between deployments.

**Fact selection.** `latest_by_concept()` picks, per concept: the annual figure
before the interim one, then the newest period end, then the longest duration.
Without that rule a quarterly fact and a 10-K fact are silently mixed and the
valuation inherits the error.

**XBRL tag merging.** Several XBRL tags map to one normalised concept (Apple
reports revenue under both `Revenues` and `RevenueFromContractWithCustomer…`).
The parser merges their observation series, so the database holds every
observation and the selection rule above picks the right one — instead of
whichever tag happened to be parsed last.

---

## 11. The ingestion pipeline

The **cascade** answers *"what is this input right now"*; the **ingestor**
answers *"go and get the data, put it in the database, and prove it worked"*.
They share the registry, the governor and the extractors, so a source behaves
identically on either path.

```
python -m app.ingest.cli sync            # the standard seed set (20 sources)
python -m app.ingest.cli sync --source treasury_par_yield_curve --force
python -m app.ingest.cli bulk --source edgar_companyfacts_bulk
python -m app.ingest.cli health           # success rate, p95 latency, staleness
python -m app.ingest.cli stats            # row counts per table
```

Each ingest:

1. **checks the credential declaration** — a missing credential is a
   configuration error, reported as `CREDENTIAL_MISSING` without touching the
   network;
2. **serves a fresh cache entry** instead of hitting the network (FR-1.3);
3. **respects the source's rate limit** and retries a 429 or a timeout with
   jittered backoff (FR-1.6);
4. **streams large payloads to disk** with a byte cap — the SEC
   `companyfacts.zip` is ~1.5 GB and must never be buffered in memory;
5. **normalises** the payload into the A7 tables;
6. **writes the rows and the cache entry** with the provenance stamp;
7. **records a `source_attempts` row**, which is what the Source Health frame
   and the FR-5.1 metrics read.

The same operations are available over HTTP (`POST /sources/{id}/sync`,
`POST /sources/sync`) and from the UI (**Sync** on every row of the Source
Health frame).

### Verified live on 2026-12-03

| Source | Result | Rows stored |
|---|---|---|
| `sec_ticker_map` | 200 | 10 348 companies |
| `edgar_submissions_api` | 200 | 1 company profile |
| `edgar_companyfacts_api` | 200 | 5 308 facts (Apple, FY2015–FY2026) |
| `edgar_companyconcept` | 200 | 11 facts |
| `edgar_frames` | 200 | 2 515 facts |
| `treasury_par_yield_curve` | 200 | 14 tenors |
| `treasury_real_yield_curve` | 200 | 5 tenors |
| `treasury_bill_rates` | 200 | 15 tenors |
| `market_quote` | 200 (after a host failover) | 366 price points |
| `worldbank_macro` | 200 | 66 observations |
| `worldbank_carbon` | 200 | 49 observations |
| `frankfurter_fx` | 200 | 4 quotes |
| `coingecko_market` | 200 | 4 metrics |
| `defillama_protocol` | 200 | 1 metric |
| `damodaran_erp` | 200 | 66 years of implied ERP |
| `damodaran_industry_betas` | 200 | 1 437 industry rows |
| `damodaran_country_risk` | 200 | 789 country rows |
| `damodaran_industry_multiples` | 200 | 459 industry rows |
| `fama_french_factors` | 200 | 1 028 factor rows |
| `epa_ghgrp` | 200 | 28 029 facility rows |

Three sources are skipped by design (the manual queue) and three are reserved
interfaces; the two bulk SEC archives are streamed by the nightly job rather
than pulled interactively.
