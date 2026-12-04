# VALOR — Source Registry (validated)

**Verification date:** 2026-12-03 · **Method:** every vendor documentation page was fetched
live and ~150 endpoints were probed with `curl` (browser UA for commercial APIs, a compliant
`User-Agent` for the SEC). Statuses below are **observed**, not remembered.

The machine-readable version of this table is
[`backend/app/data/sources.yaml`](../backend/app/data/sources.yaml); this document is the
reasoning behind every row.

---

## 1. Corrections to the PRD's assumed free-source list

| Candidate | Verdict | Correction |
|---|---|---|
| **Treasury CSV/XML** | ⚠️ **the legacy path is broken** | `…/daily-treasury-rates.csv/{year}/all` and `…/pages/xml?data=daily_treasury_yield_curve` now return **HTTP 404** — the Treasury rebuilt the site. The live endpoints are `/api/rates/daily_treasury_yield_curve/current.json` plus `/api/rates/manifest.json` (139 artefacts, each with a `sha256` — used directly as the FR-1.5 version hash). |
| **FRED API** | 🔴 **licence blocker** | The FRED API terms forbid **caching/archiving** the content and any use *"in connection with the development or training of any software program or system or machine learning, including… large language models"*. FR-1.3 wants FRED hot and FR-1.6 wants cached degradation → **demoted to `paid_reserved`**. Treasury + World Bank replace it. |
| **FRED `fredgraph.csv`** | ❌ **unverified** | Timed out on every attempt from this host. `api.stlouisfed.org` *is* reachable (clean `400` for a missing key). Do not rely on the CSV fallback. |
| **Stooq** | ❌ **unusable** | Every CSV endpoint returns **HTTP 200 with a JavaScript bot-challenge page**, even with a cookie jar. Not machine-readable. |
| **Yahoo Finance** | ⚠️ **unstable** | Cold single request → **200**; burst → **429**; `v10/quoteSummary` → **401/429** (crumb required). Undocumented endpoint, no redistribution right. Warm-path best-effort only. |
| **FMP** | ⚠️ **demo key dead** | `?apikey=demo` returns **HTTP 401 "Invalid API KEY"** on all endpoints; the docs site returns **403**. |
| **Nasdaq Data Link** | ⚠️ **mostly retired** | `data.nasdaq.com/api/v3/…` → **403** unauthenticated; the free WIKI/EOD tier is retired → `paid_reserved`. |
| **CoinGecko demo tier** | ✅ **better than expected** | **Free = 10 000 call credits/month, 100 requests/minute**, 65+ endpoints. |
| **DefiLlama** | 🔴 **redistribution forbidden** | Terms grant *"personal, non-commercial purposes"* only and set **liquidated damages up to USD 100 000 per violation**. |
| **exchangerate.host** | ⚠️ **key now required** | `401 missing_access_key`; the licence forbids transferring the data outside the app. |
| **open.er-api.com** | ⚠️ **no redistribution** | *"this license does not permit re-distribution of our data"*. |
| **Frankfurter** | ✅ **best free FX** | *"free for commercial use, including in paid products and the reports and exports they produce"*; no quotas; caching allowed. |
| **SEC EDGAR** | ✅ **confirmed** | Endpoints 200/206; the **10 req/s** cap is stated verbatim; redistribution is explicitly permitted. |
| **Damodaran** | ✅ **reachable, ⚠️ licence ambiguous** | All dataset URLs 200. No formal licence — *"no strings attached"* — but the tables are compiled from Bloomberg/Capital IQ/Compustat. |
| **ClimateWatch API** | ❌ **dead** | `/api/data`, `/api/v1/data`, `/api/countries` all → **404**. |
| **Ken French** | ✅ (some 404s) | Factor files 200; several portfolio files have drifted and 404. |

---

## 2. The registry

`ttl_hot` / `ttl_warm` / `ttl_cold` follow FR-1.3. `redistribute` answers *"may the value
appear in a customer-facing export?"* (NFR-7).

| id | category | access | endpoint | rate limit | hot | warm | cold | licence | prio | redist. |
|---|---|---|---|---|---|---|---|---|---|---|
| `edgar_companyfacts_bulk` | financial_facts | bulk_zip | `https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip` | ≤10 req/s, UA required | — | — | nightly rebuild | SEC public domain, citation expected | 10 | **true** |
| `edgar_submissions_bulk` | company_profile | bulk_zip | `https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip` | ≤10 req/s | — | — | nightly | SEC public domain | 5 | **true** |
| `edgar_companyfacts_api` | financial_facts | http_json | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | ≤10 req/s | 6 h | 24 h | 90 d | SEC public domain | 20 | **true** |
| `edgar_companyconcept` | financial_facts | http_json | `https://data.sec.gov/api/xbrl/companyconcept/CIK##########/{taxonomy}/{tag}.json` | ≤10 req/s | 6 h | 24 h | 90 d | SEC public domain | 25 | **true** |
| `edgar_frames` | financial_facts | http_json | `https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{frame}.json` | ≤10 req/s | 24 h | 7 d | 365 d | SEC public domain | 40 | **true** |
| `sec_ticker_map` | company_profile | http_json | `https://www.sec.gov/files/company_tickers.json` | ≤10 req/s | 7 d | 30 d | 365 d | SEC public domain | 5 | **true** |
| `treasury_par_yield_curve` | risk_free_rate | http_json | `https://home.treasury.gov/api/rates/daily_treasury_yield_curve/current.json` | ~1/day | **15 min** | 6 h | 365 d | US Treasury public domain — free to copy, adapt and redistribute for commercial purposes | **1** | **true** |
| `treasury_real_yield_curve` | risk_free_rate | http_xml | `https://home.treasury.gov/sites/default/files/interest-rates/real_yield.xml` | ~1/day | 1 h | 24 h | 365 d | US Treasury public domain | 15 | **true** |
| `treasury_bill_rates` | risk_free_rate | http_xml | `https://home.treasury.gov/sites/default/files/interest-rates/daily_treas_bill_rates.xml` | ~1/day | 1 h | 24 h | 365 d | US Treasury public domain | 30 | **true** |
| `market_quote` | market_data | http_json | `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}` | observed **429** under burst | 5 min | 1 h | 24 h | Yahoo OTO — personal use, no automated/commercial redistribution | 25 | **false** |
| `market_quote_paid_reserved` | market_data | paid_reserved | `reserved://market_quote_paid` | — | — | — | — | commercial licence | 100 | false |
| `damodaran_erp` | equity_risk_premium | xlsx_static | `https://pages.stern.nyu.edu/~adamodar/pc/datasets/histimpl.xls` | none | — | 90 d | 365 d | "no strings attached", vendor-derived | 5 | **false** |
| `damodaran_industry_betas` | industry_beta | xlsx_static | `…/pc/datasets/betas.xls` | none | — | 90 d | 365 d | same | 8 | **false** |
| `damodaran_country_risk` | country_risk_premium | xlsx_static | `…/pc/datasets/ctryprem.xlsx` | none | — | 90 d | 365 d | same | 10 | **false** |
| `damodaran_industry_multiples` | industry_multiples | xlsx_static | `…/pc/datasets/vebitda.xls` | none | — | 90 d | 365 d | same | 15 | **false** |
| `worldbank_macro` | macro_series | http_json | `https://api.worldbank.org/v2/country/{country}/indicator/{indicator}?format=json` | no documented cap | 24 h | 7 d | 365 d | **CC-BY 4.0** | 5 | **true** |
| `worldbank_carbon` | esg_scores | http_json | `…/indicator/EN.GHG.CO2.PC.CE.AR5?format=json` | no cap | 7 d | 30 d | 365 d | CC-BY 4.0 | 20 | **true** |
| `frankfurter_fx` | fx_spot | http_json | `https://api.frankfurter.dev/v2/rates?base={base}&quotes={quotes}` | **no quotas** | 1 h | 24 h | 365 d | **free for commercial use, including exports** | **1** | **true** |
| `fama_french_factors` | factor_data | bulk_zip | `https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_CSV.zip` | none | — | 7 d | 365 d | no licence statement, CRSP-derived | 30 | **false** |
| `epa_ghgrp` | esg_scores | bulk_zip | `https://www.epa.gov/system/files/other-files/2024-10/2023_data_summary_spreadsheets.zip` | none | — | 30 d | 365 d | US Government open data | 10 | **true** |
| `coingecko_market` | crypto_market | http_json | `https://api.coingecko.com/api/v3/coins/{coin_id}` | **100 req/min, 10 000 credits/mo** | 5 min | 15 min | 24 h | no caching encouraged, attribution required, no redistribution | **1** | **false** |
| `defillama_protocol` | defi_metrics | http_json | `https://api.llama.fi/protocol/{slug}` | free tier rate-limited | 1 h | 6 h | 24 h | **personal, non-commercial only; $100 k damages** | 2 | **false** |
| `fred_api_reserved` | macro_series | paid_reserved | `reserved://fred` | — | — | — | — | FRED terms forbid caching and AI/ML use | 90 | false |
| `paid_bloomberg_reserved` | market_data | paid_reserved | `reserved://bloomberg` | — | — | — | — | commercial licence | 100 | false |
| `manual_precedent_transactions` | precedent_transactions | manual_queue | `manual://precedent_transactions` | — | — | — | — | reviewer sign-off | 10 | false |
| `manual_private_financials` | private_financials | manual_queue | `manual://private_financials` | — | — | — | — | confidential, reviewer sign-off | 10 | false |
| `manual_esg_scores` | esg_scores | manual_queue | `manual://esg_scores` | — | — | — | — | reviewer sign-off | 5 | false |

---

## 3. Access-method taxonomy

| Method | Sources | Notes |
|---|---|---|
| `http_json` | SEC APIs, Treasury JSON, World Bank, Frankfurter, Yahoo, CoinGecko, DefiLlama | default for REST/JSON; every one needs a timeout and a circuit breaker |
| `http_csv` | (none in v1 after the Stooq/FRED removals) | kept for future sources such as OWID CO₂ |
| `http_xml` | Treasury real-yield and bill-rate curves | the XML is namespace-prefixed (`<d:NEW_DATE>`), so the parser is regex-based |
| `bulk_zip` | SEC companyfacts/submissions, Ken French, EPA GHGRP | nightly/annual batch only (FR-1.4) |
| `xlsx_static` | Damodaran ERP, betas, country risk, multiples | BIFF `.xls` and `.xlsx`; parse with `xlrd`/`openpyxl`; annual refresh each January |
| `manual_queue` | precedent transactions, private financials, private ESG | reviewer sign-off (FR-1.7) |
| `paid_reserved` | FRED, market-data vendors, Bloomberg | interface reserved only (PRD A2 non-goals); never contacted in v1 |

There is **no true FTP source**: the Ken French path contains `/ftp/` but the transport is
HTTPS.

---

## 4. Manual enrichment queue (FR-1.7)

Data that genuinely cannot be sourced free:

1. **Precedent-transaction details** — deal value, EV/EBITDA, EV/Revenue, announcement and
   close dates, synergies, consideration mix. Free sources give *announcements* only
   (target 8-Ks, press releases); the multiples need CapIQ/PitchBook or manual modelling.
2. **Private-company financial statements** — revenue/EBITDA/FCF, capex, working capital, debt
   schedules, share counts for LBO, VC method, First Chicago and SAFE conversion.
3. **Private ESG scores & controversies** — MSCI/Sustainalytics/CDP scores, controversy flags,
   litigation and regulatory fines. No free company-level ESG rating API exists at all.
4. **Private-company market comparables** — last-round SAFE pricing, valuation caps and
   discounts, peer-set construction for private comps.
5. **Management / board quality and human-capital inputs** — CLV and human-capital inputs,
   key-person risk: partly in proxy statements (DEF 14A) and 10-K narrative, but the scoring
   is manual.
6. **Crypto-specific manual items** — token unlock schedules, vesting cliffs, treasury
   allocations, insider concentration, protocol revenue splits, staking-yield assumptions.
7. **Comps-set curation** — which peers, which fiscal-year alignment, which non-GAAP
   adjustments to accept. Damodaran's industry averages are a *prior*, not a comp set.
8. **Non-US facility emissions** — EPA GHGRP covers US facilities only; ClimateWatch is dead
   and CDP is paid.

---

## 5. Licensing risk notes

### 🔴 Red — redistribution forbidden or ambiguous (excluded from exports)

| Source | Finding |
|---|---|
| FRED API | Terms forbid storing/caching/archiving, providing it to third parties, and any use *"in connection with the development or training of any software program or system or machine learning, including… large language models"*. General licence is personal, non-commercial. Required notice: *"This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."* |
| DefiLlama | Personal, non-commercial use only; bans reselling and republishing the data; liquidated damages up to USD 100 000. |
| CoinGecko | *"We do not encourage caching or storage of Data"* (refresh ≥24 h, encrypt at rest); no resale or redistribution; **"Powered by CoinGecko"** attribution in Arial ≥10 pt is mandatory. |
| open.er-api.com | *"this license does not permit re-distribution of our data"*. |
| exchangerate.host | apilayer licence forbids transferring the data outside your application. |
| Yahoo Finance | Yahoo OTO grants personal-use rights only; no automated-agent or commercial-redistribution right for `/v8/finance/chart`. |
| Damodaran | No licence exists; *"no strings attached"*; the data is compiled from Bloomberg/Capital IQ/Compustat. **Treat as `redistribute: false` until counsel clears it** — ship it as *assumptions* (sector default WACC, ERP vintage), not as exported source values. |
| Stooq / FMP / Nasdaq Data Link / ClimateWatch | Terms not cleanly obtainable and the endpoints are non-functional or paid → `paid_reserved`. |

### 🟡 Amber — redistribution allowed, conditions attach

| Source | Condition |
|---|---|
| SEC | Public information may be copied or further distributed with citation to the SEC. **Trademark trap:** *"EDGAR" and "EDGARLink" are SEC registered trademarks* — do not use them in a product or field name. |
| World Bank / OWID | CC-BY 4.0 — attribution required, indicate changes. |
| Frankfurter | Blended rates are Frankfurter's own calculation → usable in exports; **per-provider rates** remain subject to each provider's terms. Use blended only and store rate + date + `expand=providers` for audit. |
| US Treasury | *"offered free, without restriction, and available to copy, adapt, redistribute… for non-commercial or commercial purposes"*. Do not imply endorsement. |
| EPA GHGRP | US Government open data; attribute EPA; no endorsement claim. |
| Ken French | No licence statement on the page; the data is CRSP-derived. Attribution + non-commercial-research framing typical — flag as low risk but confirm. |

### 🟢 Green — clean

`treasury_*`, `wb_*`, `owid_co2`, `epa_ghgrp`, `frankfurter_fx` (blended), `sec_*` (with
citation + trademark discipline).

---

## 6. Recommended architecture consequences

1. **FRED is out of the hot path.** Treasury supplies the risk-free rate; World Bank supplies
   CPI/GDP/unemployment. FRED stays `paid_reserved` for licence reasons.
2. **Crypto values are internal-only.** CoinGecko is usable for internal computation with
   attribution; every crypto-derived figure is `redistribute: false` and is dropped from
   customer exports.
3. **Equity market data is the weak link.** SEC gives fundamentals but no price, market cap
   or beta. With Stooq blocked, the FMP demo dead and Nasdaq Data Link retired, the only
   machine-reachable price path is Yahoo — throttled, best-effort, non-redistributable. The
   design consequence: market cap and share count come from SEC
   (`dei:EntityCommonStockSharesOutstanding`) plus a price source, and the hot path always
   has a cached `STALE` fallback. A paid slot is reserved rather than pretending a free tier
   exists.
4. **Damodaran is the ERP/beta/multiple backbone but is not exportable.** It ships as
   assumptions (FR-5.2), which is a defensible use of a "no strings attached" dataset.
5. **Free ESG is a carbon proxy, not a score.** EPA GHGRP (with its facility→parent mapping)
   plus World Bank/OWID country intensity are computable inputs; everything else is manual.
6. **Use the Treasury manifest `sha256`** as the FR-1.5 `version_hash` for the risk-free curve
   — a first-class, machine-readable version stamp.

---

## 7. Explicitly unverified / unusable as of 2026-12-03

`fred_graph_csv` (timeout from this host) · `stooq_daily` (bot-challenge) · `fmp_free` (401) ·
`nasdaq_datalink` (403/400) · `climatewatch_api` (404) · the *content* of `fred_api_v1`
(key-gated — only the 400 error path was observed).
