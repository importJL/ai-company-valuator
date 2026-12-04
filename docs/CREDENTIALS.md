# VALOR — Credentials & Access Requirements

Every source in the registry declares what it needs before it can be fetched. The
declaration lives in `backend/app/data/sources.yaml` under `credential:` and is
surfaced through `GET /sources`, the Source Health frame and
`python -m app.ingest.cli list`.

```yaml
credential:
  required: true          # the source cannot be fetched without it
  env: VALOR_EDGAR_USER_AGENT   # the environment variable that holds the value
  header: x-cg-pro-api-key      # optional — how the value is transmitted
  query: api_key                # optional
  scheme: Bearer                # optional
  notes: "…"
```

Secrets are read from the process environment or the local `backend/.env` file
and are never written to a log line or a provenance record (PRD NFR-4). Values
exported in the process environment take precedence over values in the file.

---

## 1. The short answer

**Eleven of the twenty-eight registered sources need a credential.** Seven of them
need the *same* one — the SEC's declared User-Agent — and it is the only one
that must be set for the platform to work end to end.

| Requirement | Sources | Variable | Kind |
|---|---|---|---|
| **Required** | 7 SEC sources | `VALOR_EDGAR_USER_AGENT` | declared User-Agent (a policy declaration, not a secret) |
| **Required** (reserved, not contacted in v1) | `market_quote_paid_reserved`, `fred_api_reserved`, `paid_bloomberg_reserved` | `VALOR_MARKET_DATA_KEY`, `VALOR_FRED_API_KEY`, `VALOR_BLOOMBERG_KEY` | API key / bearer token |
| **Optional** | `coingecko_market` | `VALOR_COINGECKO_API_KEY` | API key that upgrades the free tier |
| **None** | the other 17 sources | — | open, no registration, no key |

**Everything VALOR actually fetches today works without any secret at all.**
The SEC User-Agent is the only mandatory setting, and it ships with a sensible
default (`VALOR/0.1 (research@example.com)`) — set it to a real contact address
before running at scale, as the SEC's fair-access policy asks.

---

## 2. Sources that require a credential

### 2.1 SEC EDGAR — `VALOR_EDGAR_USER_AGENT` (required)

| Source id | Access | Category | Priority |
|---|---|---|---|
| `sec_ticker_map` | http_json | company_profile | 5 |
| `edgar_submissions_api` | http_json | company_profile | 15 |
| `edgar_companyfacts_api` | http_json | financial_facts | 20 |
| `edgar_companyconcept` | http_json | financial_facts | 25 |
| `edgar_frames` | http_json | financial_facts | 40 |
| `edgar_companyfacts_bulk` | bulk_zip | financial_facts | 10 |
| `edgar_submissions_bulk` | bulk_zip | company_profile | 5 |

The SEC does not issue keys; it requires a **descriptive User-Agent with contact
details** on every request and caps traffic at 10 requests/second *across the
whole deployment* ("regardless of the number of machines used"). Its
[privacy & security policy](https://www.sec.gov/privacy) permits copying and
redistribution with citation — but **`EDGAR` and `EDGARLink` are SEC registered
trademarks**, so they must not appear in a product or field name.

```bash
export VALOR_EDGAR_USER_AGENT="VALOR/0.1 (your.name@yourcompany.com)"
```

*Declared as required* because a request without it is refused (HTTP 403) and
the circuit breaker then opens. The application supplies its configured
User-Agent as the credential value, so the declaration is satisfied by the
settings rather than by the environment — the environment variable only has to
exist if you want a different identity.

### 2.2 Reserved, credentialed sources (interfaces only — not contacted in v1)

| Source id | Variable | Header | Notes |
|---|---|---|---|
| `market_quote_paid_reserved` | `VALOR_MARKET_DATA_KEY` | `Authorization: Bearer …` | slot for a licensed market-data vendor |
| `fred_api_reserved` | `VALOR_FRED_API_KEY` | `?api_key=` | reserved because the FRED API terms forbid caching and AI/ML use of the content — see [`SOURCE_REGISTRY.md`](./SOURCE_REGISTRY.md) |
| `paid_bloomberg_reserved` | `VALOR_BLOOMBERG_KEY` | — | the PRD lists paid vendors as a v1 non-goal |

These are declared so the registry can describe the whole access surface, but
the ingestion pipeline **skips them** (`status: SKIPPED`, `error_code: RESERVED`)
rather than failing.

### 2.3 Optional credentials

| Source id | Variable | Header | Effect when unset |
|---|---|---|---|
| `coingecko_market` | `VALOR_COINGECKO_API_KEY` | `x-cg-pro-api-key` | the free tier is used: 100 requests/minute, 10 000 credits/month |

---

## 3. Sources that need no credential

| Source id | Access | Category | Tier | Why it is open |
|---|---|---|---|---|
| `treasury_par_yield_curve` | http_json | risk_free_rate | hot | US Government public domain; explicitly redistributable |
| `treasury_real_yield_curve` | http_xml | risk_free_rate | hot | as above |
| `treasury_bill_rates` | http_xml | risk_free_rate | hot | as above |
| `market_quote` | http_json | market_data | hot | no key, but rate-limited and **not redistributable** |
| `frankfurter_fx` | http_json | fx_spot | hot | explicitly free for commercial use, including in exports |
| `worldbank_macro` | http_json | macro_series | warm | CC BY 4.0 |
| `worldbank_carbon` | http_json | esg_scores | warm | CC BY 4.0 |
| `damodaran_erp` | xlsx_static | equity_risk_premium | cold | open workbook, "no strings attached" — **not redistributable** |
| `damodaran_industry_betas` | xlsx_static | industry_beta | cold | as above |
| `damodaran_country_risk` | xlsx_static | country_risk_premium | cold | as above |
| `damodaran_industry_multiples` | xlsx_static | industry_multiples | cold | as above |
| `fama_french_factors` | bulk_zip | factor_data | cold | open archive; attribution expected |
| `epa_ghgrp` | bulk_zip | esg_scores | cold | US Government open data |
| `defillama_protocol` | http_json | defi_metrics | hot | no key — but **personal, non-commercial use only** |
| `manual_precedent_transactions` | manual_queue | precedent_transactions | cold | supplied by a reviewer, not fetched |
| `manual_private_financials` | manual_queue | private_financials | cold | as above |
| `manual_esg_scores` | manual_queue | esg_scores | cold | as above |

Two of these carry a licence restriction even though they need no credential:
`market_quote` (Yahoo — personal use, no redistribution) and `defillama_protocol`
(personal, non-commercial only). Both are flagged `redistribute: false`, so the
export writers drop any figure derived from them (PRD NFR-7).

---

## 4. Configuring credentials

```bash
# From the repository root, copy the example and edit backend/.env.
cp backend/.env.example backend/.env
```

The [`.env.example`](../backend/.env.example) lists the supported credential
variables and notes which are optional or reserved. `backend/.env` is ignored by
git. VALOR reads it regardless of the current working directory; exported
process-environment values take precedence. A missing credential never breaks a
request: the source is skipped with the reason `CREDENTIAL_MISSING`, the attempt
is logged, and the cascade moves on to the next source in priority order.

### Where a credential is transmitted

| Kind | Transport | Example |
|---|---|---|
| declared User-Agent | `User-Agent` header | SEC |
| API key in a header | the header named in the registry | `x-cg-pro-api-key` |
| API key in the query | the query parameter named in the registry | `?api_key=` |
| bearer token | `Authorization: Bearer …` | reserved market-data vendor |

Query-parameter credentials end up in the request URL, so they can appear in an
upstream access log. The registry therefore prefers headers, and the sources
that use a query parameter are reserved interfaces that are not contacted in v1.

---

## 5. Verifying the configuration

```bash
cd backend

# every source, its credential requirement and whether it is present
python -m app.ingest.cli list

# fetch one source and store it
python -m app.ingest.cli sync --source treasury_par_yield_curve --force

# the operational state of every source
python -m app.ingest.cli health
```

The Source Health frame shows the same information in the UI: a **missing**
badge on a required credential, the success rate, the p95 latency and the
staleness of every source.

---

## 6. Summary table

| # | Source | Credential | Required? | Works without it? |
|---|---|---|---|---|
| 1 | `sec_ticker_map` | `VALOR_EDGAR_USER_AGENT` | yes | no — HTTP 403 |
| 2 | `edgar_submissions_api` | `VALOR_EDGAR_USER_AGENT` | yes | no — HTTP 403 |
| 3 | `edgar_companyfacts_api` | `VALOR_EDGAR_USER_AGENT` | yes | no — HTTP 403 |
| 4 | `edgar_companyconcept` | `VALOR_EDGAR_USER_AGENT` | yes | no — HTTP 403 |
| 5 | `edgar_frames` | `VALOR_EDGAR_USER_AGENT` | yes | no — HTTP 403 |
| 6 | `edgar_companyfacts_bulk` | `VALOR_EDGAR_USER_AGENT` | yes | no — HTTP 403 |
| 7 | `edgar_submissions_bulk` | `VALOR_EDGAR_USER_AGENT` | yes | no — HTTP 403 |
| 8 | `coingecko_market` | `VALOR_COINGECKO_API_KEY` | no | yes — free tier (100 rpm) |
| 9 | `market_quote_paid_reserved` | `VALOR_MARKET_DATA_KEY` | yes | reserved — not contacted |
| 10 | `fred_api_reserved` | `VALOR_FRED_API_KEY` | yes | reserved — not contacted |
| 11 | `paid_bloomberg_reserved` | `VALOR_BLOOMBERG_KEY` | yes | reserved — not contacted |
