# VALOR — API Contract

The PRD's A8 surface, as implemented. The FastAPI app publishes the machine-readable version
at **`GET /openapi.json`**; the frontend's TypeScript types in
[`frontend/src/types/api.ts`](../frontend/src/types/api.ts) mirror it.

Base URL in development: `http://127.0.0.1:8000` (the Vite dev server proxies `/api` to it).

---

## `POST /companies/resolve`

Ticker / CIK / name → company + securities.

```jsonc
// request
{ "query": "AAPL", "as_of": "2026-12-02" }

// response 200
{
  "company_id": "c_123",
  "ticker": "AAPL",
  "cik": "0000320193",
  "name": "Apple Inc.",
  "sector": "Technology",
  "industry": "Consumer Electronics",
  "lifecycle_stage": "mature",
  "currency": "USD",
  "securities": [
    { "class": "common", "shares_out": 15_000_000_000, "liquidation_pref": 0, "conversion_terms": null }
  ],
  "matched_by": "cascade"
}
```

---

## `POST /data/hydrate`

Trigger the cascade for one input category and return the provenance.

```jsonc
// request
{ "company_id": "c_123", "category": "financial_facts", "key": "cik=0000320193", "run_id": "run_x" }

// response 200
{
  "category": "financial_facts",
  "key": "cik=0000320193",
  "value": { "facts": { "revenue": { "value": 391035000000, "unit": "USD" } } },
  "stale": false,
  "manual_required": false,
  "provenance": {
    "source_id": "edgar_companyfacts_api",
    "category": "financial_facts",
    "retrieval_ts": "2026-12-02T09:14:22Z",
    "as_of_date": "2026-11-01",
    "version_hash": "a91f3c7d20b45e18",
    "confidence": "FRESH",
    "ttl_class": "cold",
    "license": "SEC public domain — may be copied or further distributed with citation to the SEC",
    "redistribute": true,
    "url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"
  },
  "attempts": [
    { "source_id": "edgar_companyconcept", "status": "NOT_FOUND", "latency_ms": 142.3, "error_code": "NOT_FOUND" },
    { "source_id": "edgar_companyfacts_api", "status": "SUCCESS", "latency_ms": 418.7, "confidence": "FRESH" }
  ]
}
```

---

## `GET /data/provenance/{run_id}`

The full source-attempt log for a run, plus the provenance records.

```jsonc
{
  "run_id": "run_x",
  "attempts": [ /* SourceAttempt[] */ ],
  "provenance": [ /* Provenance[] */ ],
  "dataset_version": "a91f3c7d20b45e18"
}
```

---

## `POST /valuations`

Run one or many methods → briefs, and (optionally) the reconciled ensemble.

```jsonc
// request — the PRD's sketch
{
  "company_id": "c_123",
  "as_of": "2026-12-02",
  "ticker": "MSFT",
  "force": false,
  "methods": ["dcf_enterprise", "rim", "trading_comps", "precedent_txns",
              "first_chicago", "replacement_cost"],
  "assumptions": { "wacc": null, "terminal_g": 0.025, "erp_vintage": "2026-01", "seed": 42 },
  "simulation": { "enabled": true, "paths": 10000, "seed": 42 },
  "ensemble": { "algorithm": "auto" }
}

// response 200
{
  "run": {
    "id": "run_030c10dbd49d",
    "company_id": "c_123",
    "as_of": "2026-12-02",
    "engine_version": "0.1.0",
    "dataset_version": "a91f3c7d20b45e18",
    "seed": 42,
    "status": "SUCCEEDED",
    "created_by": "analyst@example.com",
    "inputs_hash": "3f0c1a7d9e2b4c58",
    "methods": ["dcf_enterprise", "rim"]
  },
  "briefs": [ /* ValuationBrief[] — one per requested method, excluded ones included */ ],
  "ensemble": {
    "algorithm": "linear_pool",
    "point": 10_360_160_000,
    "p10": 4_234_587_527, "p25": null, "p50": 9_841_316_994, "p75": null, "p90": 12_398_105_973,
    "currency": "USD",
    "weighted_mean": null, "weighted_median": null, "geometric_mean": null, "harmonic_mean": null,
    "effective_methods": 4.72,
    "disagreement": 0.465,
    "confidence": 0.703,
    "confidence_band": "Moderate",
    "narrative": "Consensus centres on USD 10.36B equity value …",
    "method_weights": { "dcf_enterprise": 0.19, "trading_comps": 0.256 },
    "excluded": [ { "method": "ddm", "reason": "hard gate: no dividend history" } ],
    "per_share": { "p10": 19.8, "p50": 45.9, "p90": 57.8 },
    "diagnostics": { "D": 0.465, "N_eff": 4.72, "C_data": 0.853, "C_cons": 0.604 },
    "status": "SUCCEEDED"
  },
  "provenance": [ /* Provenance[] */ ],
  "attempts": [ /* SourceAttempt[] */ ],
  "football_field": {
    "run_id": "run_030c10dbd49d",
    "currency": "USD",
    "entries": [
      { "method": "dcf_enterprise", "family": "income", "low": 0, "mid": 0, "high": 0,
        "point": 8_083_706_206, "applicable": true, "exclusion_reason": null, "weight": 0.19 }
    ],
    "consolidated": { "p10": 4_234_587_527, "p50": 9_841_316_994, "p90": 12_398_105_973 },
    "per_share": { "p10": 19.8, "p50": 45.9, "p90": 57.8 }
  },
  "details": {
    "dcf_enterprise": {
      "method": "dcf_enterprise",
      "derivation": [
        { "label": "Base FCFF", "formula": "FCFF₀ = EBIT×(1−t) + D&A − Capex − ΔNWC",
          "substituted": "441,600,000×(1−0.21) + 96,000,000 − 138,000,000 − 0",
          "result": 306_960_000, "note": null }
      ],
      "sensitivities": [
        { "driver": "wacc", "elasticity": -1.477, "value_at_base": 0.085, "value_shocked": 0.08925, "unit": "%" }
      ],
      "diagnostics": { "tv_share": 0.796, "implied_exit_multiple": 21.4 },
      "warnings": [],
      "engine_version": "1.0.0"
    }
  },
  "peers": [ { "ticker": "PEER", "ev_ebitda": 18.4, "ev_sales": 6.1, "pe": 31.2 } ],
  "acquisition": { "ticker": "MSFT", "inputs": [ /* … */ ], "problems": [ /* … */ ] },
  "forecast": {
    "fcff_growth": 0.1612, "tax_rate": 0.194, "fcff": 69352719593.4,
    "risk_free_rate": 0.0507, "erp": 0.0423, "wacc": 0.0749,
    "industry": "Software (System & Application)", "industry_exact": true,
    "source": { "fcff": "financial_facts:cfo − capex + after-tax interest" }
  }
}
```

**Contract notes**

* `briefs` always contains **one entry per requested method** — excluded methods are
  returned with `applicable: false` and an `exclusion_reason` (B12 principle 1).
* `ensemble` may be `null` only if the request asked for no ensemble.
* `details` is keyed by method id and carries the derivation the Method Inspector renders.

---

## `POST /ensembles`

Consolidate briefs supplied by the caller.

```jsonc
// request
{ "briefs": [ /* ValuationBrief[] */ ], "algorithm": "auto", "assumptions": { "wacc": 0.085 } }

// response 200 — an EnsembleResult, same shape as above
```

---

## `GET /valuations/{run_id}/football-field`

The chart payload (PRD FR-3.4). `404` when the run is unknown.

---

## `GET /runs/{run_id}` · `GET /runs`

The immutable run record plus its audit entries:

```jsonc
{
  "run": { /* ValuationRun */ },
  "audit": [
    { "run_id": "run_x", "actor": "analyst@example.com", "action": "valuation.run",
      "payload_hash": "77e21b90aa4c3f52", "ts": "2026-12-02T09:14:22Z", "payload": { } }
  ]
}
```

---

## `POST /backtests`

```jsonc
// request
{ "deal_set": "historical-v1", "methods": ["dcf_enterprise", "trading_comps"], "ensemble_algorithm": "auto" }

// response 200
{
  "n_deals": 120,
  "mape": 0.184,
  "pinball_10": 0.061, "pinball_90": 0.052,
  "coverage_80": 0.808,
  "sharpness": 0.412,
  "skill_vs_best_single": 0.223,
  "per_method_mape": { "dcf_enterprise": 0.235, "trading_comps": 0.211 },
  "passed": true,
  "notes": ["Ensemble accepted: MAPE skill and interval coverage both pass."]
}
```

---

## `WS /runs/{run_id}/stream`

Progress events (PRD A8):

```jsonc
{ "type": "connected", "run_id": "run_x", "message": "stream opened" }
{ "type": "heartbeat", "run_id": "run_x" }
{ "type": "progress", "run_id": "run_x", "stage": "engine:dcf_enterprise", "value": 1 }
```

---

## `POST /companies/{ticker}/sync`

Download whatever is missing or stale for a company and report every input.

```jsonc
// request
{ "as_of": "2026-12-03", "force": false }

// response 200
{
  "ticker": "MSFT",
  "company_id": "cik_0000789019",
  "company_name": "MICROSOFT CORP",
  "as_of": "2026-12-03",
  "resolved_by": "database",
  "usable": true,
  "inputs": [
    { "key": "company_profile",  "label": "Company profile",  "state": "FRESH",
      "source_id": "edgar_submissions_api", "rows": 1, "retrieved_at": "2026-12-03T13:41:02",
      "age_hours": 0.0, "version_hash": "b71c0f5a9d2e4c13", "reason": null,
      "detail": null, "action": "downloaded", "required": true },
    { "key": "financial_facts",  "label": "Financial facts",  "state": "FRESH",
      "source_id": "edgar_companyfacts_api", "rows": 5596, "action": "downloaded", "required": true },
    { "key": "market_quote",     "label": "Market quote",     "state": "FAILED",
      "source_id": "market_quote", "rows": 0, "reason": "RATE_LIMITED",
      "detail": "HTTP 429 — rate limited", "action": "failed", "required": true }
  ],
  "problems": ["Market quote: RATE_LIMITED — HTTP 429 — rate limited"]
}
```

`state` is `FRESH` (within the source's TTL), `STALE` (present but past its
TTL, or the refresh failed and the stored copy is being served), `MISSING`
(never downloaded), `FAILED` (the download or the extraction failed — the reason
is in `reason`/`detail`) or `SKIPPED` (a manual-queue or reserved source).

## `GET /companies/{ticker}/readiness`

What is stored for a company right now, without downloading anything.

## `POST /companies/{ticker}/peers`

Build the peer set: the SEC ticker map has no industry code, so the SIC code is
fetched for a bounded sample of stored companies; the peer set is then the
same-industry companies whose facts are already stored.

## `POST /sources/{source_id}/sync`

Fetch one registered source **live** and store the result. This is the
operational path behind the **Sync** button on the Source Health frame.

```jsonc
// request
{ "key": "cik=0000320193", "company_id": "cik_0000320193", "force": true }

// response 200
{
  "source_id": "edgar_companyfacts_api",
  "category": "financial_facts",
  "status": "SUCCESS",
  "rows": { "financial_facts": 5308 },
  "total_rows": 5308,
  "latency_ms": 164.0,
  "detail": "5308 rows written",
  "error_code": null,
  "version_hash": "b71c0f5a9d2e4c13",
  "confidence": "FRESH",
  "cache_key": "edgar_companyfacts_api:cik=0000320193",
  "from_cache": false
}
```

`status` is one of `SUCCESS`, `NOT_FOUND`, `RATE_LIMITED`, `MALFORMED`,
`TIMEOUT`, `ERROR` or `SKIPPED` (a manual-queue or reserved source). A missing
credential returns `error_code: "CREDENTIAL_MISSING"` — the request itself still
succeeds, so the UI can show the reason per row.

## `POST /sources/sync`

```jsonc
// request
{ "jobs": [{ "source_id": "treasury_par_yield_curve", "key": "" }], "force": true }

// response 200
{ "results": [ /* IngestResult[] */ ], "total_rows": 14 }
```

## `GET /sources/health`

Per-source success rate, p95 latency and staleness, read from the
`source_attempts` table.

```jsonc
{
  "sources": [
    {
      "source_id": "treasury_par_yield_curve",
      "category": "risk_free_rate",
      "attempts": 5, "successes": 3, "success_rate": 0.6,
      "avg_latency_ms": 1454.0, "p95_latency_ms": 1684.0,
      "last_success_at": "2026-12-03T13:22:11", "last_failure_at": null,
      "last_error": null, "staleness_days": 0
    }
  ]
}
```

## `GET /data/stats`

Row counts per table in the local database, plus the cache statistics.

## `GET /data/companies` · `GET /data/companies/{company_id}`

The stored companies (searchable with `?q=`), and one company with its
securities, its latest fact per concept and the list of concepts.

## `GET /data/series/{series_id}`

A stored market-input or macro series — e.g. `ust_10y`, `price:AAPL`,
`fx:USD_EUR`, `crypto:bitcoin:price`, `defi:aave-v3:tvl`.

## `GET /data/reference/{dataset}`

The rows of a stored reference dataset: `equity_risk_premium`,
`industry_betas`, `country_risk_premium`, `industry_multiples`,
`fama_french_factors`, `epa_ghgrp`.

## `GET /datasets`

The cold-tier artefact registry — the bulk archives streamed to disk.

## `GET /data/cache`

The persistent cache entries with their TTL, confidence flag and licence.

## Supporting endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/sources` | the source registry as data — id, category, access method, endpoint, rate limit, TTLs, licence, `redistribute`, priority, **credential declaration** and **live health** |
| `GET` | `/methods` | the A3 method-coverage matrix with implementation status |
| `GET` | `/healthz` | liveness |
| `GET` | `/readyz` | readiness (registry path, persistent store) |
| `GET` | `/openapi.json` | the machine-readable contract |

---

## Error contract

| Situation | Status | Body |
|---|---|---|
| Invalid request body | 422 | FastAPI's validation error array |
| Un-provenanced value reaching a calculation | 422 | `{ "error": "value 'x' has no provenance …" }` |
| Unknown run | 404 | `{ "detail": "run 'x' not found" }` |
| Upstream source failure | **never** an error — a stale value or a queued manual task | — |

Every response carries `x-request-id` and `x-duration-ms` headers.
