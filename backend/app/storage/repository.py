"""Repositories — the typed data-access layer over the local database.

Each repository owns one table (or a small group of closely-related tables) and
returns plain dictionaries, so the API layer can serialise them without knowing
the storage details.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.storage.database import Database, dumps, loads, new_id, now


class BaseRepository:
    def __init__(self, db: Database) -> None:
        self.db = db


# --------------------------------------------------------------------------- #
# Reference data
# --------------------------------------------------------------------------- #


class CompanyRepository(BaseRepository):
    """`companies` and `securities` (PRD A7)."""

    def upsert_company(self, company: dict[str, Any]) -> str:
        company_id = company.get("id") or new_id("c")
        row = {
            "id": company_id,
            "cik": company.get("cik"),
            "lei": company.get("lei"),
            "ticker": company.get("ticker"),
            "name": company.get("name") or company.get("title") or company_id,
            "sector": company.get("sector"),
            "industry": company.get("industry"),
            "lifecycle_stage": company.get("lifecycle_stage"),
            "currency": company.get("currency") or "USD",
            "fiscal_year_end": company.get("fiscal_year_end"),
            "country": company.get("country"),
            "sic": company.get("sic"),
            "sic_description": company.get("sic_description"),
            "exchange": company.get("exchange"),
            "entity_type": company.get("entity_type"),
            "source_id": company.get("source_id"),
            "retrieved_at": now(),
            "version_hash": company.get("version_hash"),
            "payload_json": dumps(company.get("payload")),
        }
        self.db.upsert("companies", ["id"], row)
        ticker_values = company.get("tickers") or []
        if company.get("ticker"):
            ticker_values = [*ticker_values, company["ticker"]]
        ticker_rows = {
            (str(ticker).strip().upper(), company_id)
            for ticker in ticker_values
            if ticker and str(ticker).strip()
        }
        self.db.executemany(
            """
            INSERT INTO company_tickers (ticker, company_id) VALUES (?, ?)
            ON CONFLICT (ticker) DO UPDATE SET company_id = EXCLUDED.company_id
            """,
            ticker_rows,
        )
        return company_id

    def upsert_security(self, security: dict[str, Any]) -> str:
        security_id = security.get("id") or new_id("sec")
        self.db.upsert(
            "securities",
            ["id"],
            {
                "id": security_id,
                "company_id": security.get("company_id"),
                "class": security.get("class"),
                "shares_out": security.get("shares_out"),
                "liquidation_pref": security.get("liquidation_pref"),
                "conversion_terms": dumps(security.get("conversion_terms")),
                "currency": security.get("currency"),
                "source_id": security.get("source_id"),
                "retrieved_at": now(),
                "version_hash": security.get("version_hash"),
            },
        )
        return security_id

    def get(self, company_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM companies WHERE id = ?", [company_id])
        if row:
            row["payload_json"] = loads(row.get("payload_json"))
        return row

    def find_by_ticker(self, ticker: str) -> dict[str, Any] | None:
        return self.db.query_one(
            """
            SELECT companies.*
            FROM companies
            LEFT JOIN company_tickers
              ON company_tickers.company_id = companies.id
             AND UPPER(company_tickers.ticker) = UPPER(?)
            WHERE UPPER(COALESCE(companies.ticker, '')) = UPPER(?)
               OR company_tickers.ticker IS NOT NULL
            LIMIT 1
            """,
            [ticker, ticker],
        )

    def find_by_cik(self, cik: str) -> dict[str, Any] | None:
        normalised = cik.lstrip("CIK").lstrip("0").zfill(10) if cik.isdigit() else cik
        return self.db.query_one(
            "SELECT * FROM companies WHERE LTRIM(cik, '0') = LTRIM(?, '0') LIMIT 1", [normalised]
        )

    def search(self, term: str, limit: int = 25) -> list[dict[str, Any]]:
        like = f"%{term}%"
        return self.db.query(
            """
            SELECT id, ticker, name, cik, sector, industry, currency, retrieved_at
            FROM companies
            WHERE UPPER(name) LIKE UPPER(?) OR UPPER(COALESCE(ticker, '')) LIKE UPPER(?)
            ORDER BY CASE WHEN UPPER(COALESCE(ticker, '')) = UPPER(?) THEN 0 ELSE 1 END, name
            LIMIT ?
            """,
            [like, like, term, limit],
        )

    def list_all(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM companies ORDER BY retrieved_at DESC NULLS LAST, name LIMIT ?", [limit]
        )

    def securities_for(self, company_id: str) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM securities WHERE company_id = ?", [company_id])

    def by_sic_prefix(self, sic: str, limit: int = 50) -> list[dict[str, Any]]:
        """Companies whose SIC code shares the given prefix (an industry)."""

        if not sic:
            return []
        return self.db.query(
            """
            SELECT * FROM companies
            WHERE sic IS NOT NULL AND LTRIM(sic, '0') LIKE ?
            ORDER BY name
            LIMIT ?
            """,
            [f"{sic.strip()}%", limit],
        )

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM companies") or 0)


# --------------------------------------------------------------------------- #
# Facts and market data
# --------------------------------------------------------------------------- #


class FactRepository(BaseRepository):
    """`financial_facts` (PRD A7)."""

    def upsert_many(self, facts: list[dict[str, Any]]) -> int:
        rows = []
        for fact in facts:
            rows.append(
                [
                    fact.get("id") or new_id("fact"),
                    fact.get("company_id"),
                    fact.get("concept"),
                    fact.get("value"),
                    fact.get("unit"),
                    fact.get("period_start"),
                    fact.get("period_end"),
                    fact.get("form_type"),
                    fact.get("accession_no"),
                    fact.get("fiscal_year"),
                    fact.get("fiscal_period"),
                    fact.get("source_id"),
                    fact.get("retrieved_at") or now(),
                    fact.get("version_hash"),
                    dumps(fact.get("payload")),
                ]
            )
        if not rows:
            return 0
        self.db.executemany(
            """
            INSERT INTO financial_facts
              (id, company_id, concept, value, unit, period_start, period_end, form_type,
               accession_no, fiscal_year, fiscal_period, source_id, retrieved_at,
               version_hash, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
              value = EXCLUDED.value, unit = EXCLUDED.unit,
              period_start = EXCLUDED.period_start, period_end = EXCLUDED.period_end,
              retrieved_at = EXCLUDED.retrieved_at, version_hash = EXCLUDED.version_hash,
              payload_json = EXCLUDED.payload_json
            """,
            rows,
        )
        return len(rows)

    def for_company(self, company_id: str, concept: str | None = None) -> list[dict[str, Any]]:
        if concept:
            return self.db.query(
                """
                SELECT * FROM financial_facts
                WHERE company_id = ? AND concept = ?
                ORDER BY period_end DESC NULLS LAST, retrieved_at DESC
                """,
                [company_id, concept],
            )
        return self.db.query(
            """
            SELECT * FROM financial_facts WHERE company_id = ?
            ORDER BY concept, period_end DESC NULLS LAST
            """,
            [company_id],
        )

    def latest_by_concept(self, company_id: str) -> dict[str, dict[str, Any]]:
        """The most recent value per concept — the shape the engines consume.

        Two rules keep the numbers meaningful:

        1. **annual before quarterly** — a fiscal-year figure is the comparable
           unit for a valuation, so ``FY`` rows win over interim ones;
        2. **newest period first** — the latest period end wins, so a 52-week
           fiscal year is not displaced by an older 53-week one; the duration
           only breaks ties between rows with the same period end.

        Instant concepts (assets, equity, cash) have no period start, so the
        duration term is null and the period end decides.
        """

        rows = self.db.query(
            """
            SELECT DISTINCT ON (concept) *
            FROM financial_facts
            WHERE company_id = ?
            ORDER BY concept,
                     CASE WHEN fiscal_period = 'FY' THEN 0 ELSE 1 END,
                     period_end DESC NULLS LAST,
                     date_diff('day', period_start, period_end) DESC NULLS LAST,
                     retrieved_at DESC
            """,
            [company_id],
        )
        return {row["concept"]: row for row in rows}

    def fact_series(self, company_id: str, concept: str) -> list[dict[str, Any]]:
        """Every stored observation of one concept, oldest first."""

        return self.db.query(
            """
            SELECT * FROM financial_facts
            WHERE company_id = ? AND concept = ?
            ORDER BY period_end NULLS LAST, retrieved_at
            """,
            [company_id, concept],
        )

    def concepts(self, company_id: str) -> list[str]:
        return [
            row["concept"]
            for row in self.db.query(
                "SELECT DISTINCT concept FROM financial_facts "
                "WHERE company_id = ? ORDER BY concept",
                [company_id],
            )
        ]

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM financial_facts") or 0)


class MarketInputRepository(BaseRepository):
    """`market_inputs` and `macro_series` (PRD A7)."""

    def upsert_market_inputs(self, rows: list[dict[str, Any]]) -> int:
        payload = [
            [
                row.get("id") or new_id("mi"),
                row.get("series_id"),
                row.get("category"),
                row.get("as_of"),
                row.get("value"),
                row.get("unit"),
                row.get("source_id"),
                row.get("retrieved_at") or now(),
                row.get("ttl_class"),
                row.get("version_hash"),
                dumps(row.get("payload")),
            ]
            for row in rows
        ]
        if not payload:
            return 0
        self.db.executemany(
            """
            INSERT INTO market_inputs
              (id, series_id, category, as_of, value, unit, source_id, retrieved_at,
               ttl_class, version_hash, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
              value = EXCLUDED.value, as_of = EXCLUDED.as_of,
              retrieved_at = EXCLUDED.retrieved_at, version_hash = EXCLUDED.version_hash,
              payload_json = EXCLUDED.payload_json
            """,
            payload,
        )
        return len(payload)

    def upsert_macro_series(self, rows: list[dict[str, Any]]) -> int:
        payload = [
            [
                row.get("id") or new_id("ms"),
                row.get("series_id"),
                row.get("country"),
                row.get("indicator"),
                row.get("as_of"),
                row.get("value"),
                row.get("unit"),
                row.get("source_id"),
                row.get("retrieved_at") or now(),
                row.get("version_hash"),
            ]
            for row in rows
        ]
        if not payload:
            return 0
        self.db.executemany(
            """
            INSERT INTO macro_series
              (id, series_id, country, indicator, as_of, value, unit, source_id,
               retrieved_at, version_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
              value = EXCLUDED.value, as_of = EXCLUDED.as_of,
              retrieved_at = EXCLUDED.retrieved_at, version_hash = EXCLUDED.version_hash
            """,
            payload,
        )
        return len(payload)

    def market_series(self, series_id: str, limit: int = 500) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM market_inputs WHERE series_id = ? ORDER BY as_of DESC LIMIT ?",
            [series_id, limit],
        )

    def macro_series(self, series_id: str, limit: int = 500) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM macro_series WHERE series_id = ? ORDER BY as_of DESC LIMIT ?",
            [series_id, limit],
        )

    def latest_macro(self, series_id: str) -> dict[str, Any] | None:
        return self.db.query_one(
            "SELECT * FROM macro_series WHERE series_id = ? ORDER BY as_of DESC LIMIT 1",
            [series_id],
        )

    def counts(self) -> dict[str, int]:
        return {
            "market_inputs": int(self.db.scalar("SELECT COUNT(*) FROM market_inputs") or 0),
            "macro_series": int(self.db.scalar("SELECT COUNT(*) FROM macro_series") or 0),
        }


class ReferenceDatasetRepository(BaseRepository):
    """`reference_datasets` — the long-form rows of Damodaran and friends."""

    def upsert_rows(self, dataset: str, source_id: str, rows: list[dict[str, Any]]) -> int:
        payload = [
            [
                row.get("id") or new_id("ref"),
                dataset,
                row.get("row_label"),
                row.get("col_label"),
                row.get("value"),
                row.get("unit"),
                source_id,
                row.get("retrieved_at") or now(),
                row.get("version_hash"),
                dumps(row.get("payload")),
            ]
            for row in rows
        ]
        if not payload:
            return 0
        self.db.executemany(
            """
            INSERT INTO reference_datasets
              (id, dataset, row_label, col_label, value, unit, source_id, retrieved_at,
               version_hash, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
              value = EXCLUDED.value, retrieved_at = EXCLUDED.retrieved_at,
              version_hash = EXCLUDED.version_hash, payload_json = EXCLUDED.payload_json
            """,
            payload,
        )
        return len(payload)

    def replace_dataset(self, dataset: str, source_id: str, rows: list[dict[str, Any]]) -> int:
        """Replace a dataset wholesale — a reference file is a version, not a stream.

        Leaving the previous version's rows behind would mix two vintages of the
        same series (the ERP table changed shape between releases).
        """

        self.db.execute("DELETE FROM reference_datasets WHERE dataset = ?", [dataset])
        return self.upsert_rows(dataset, source_id, rows)

    def dataset(self, name: str, limit: int = 500) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM reference_datasets WHERE dataset = ? LIMIT ?", [name, limit]
        )

    def datasets(self) -> list[dict[str, Any]]:
        return self.db.query(
            """
            SELECT dataset, source_id, COUNT(*) AS rows,
                   MAX(retrieved_at) AS retrieved_at
            FROM reference_datasets GROUP BY dataset, source_id ORDER BY dataset
            """
        )

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM reference_datasets") or 0)


# --------------------------------------------------------------------------- #
# Operational tables
# --------------------------------------------------------------------------- #


class AttemptRepository(BaseRepository):
    """`source_attempts` plus the `source_health` rollup (PRD FR-5.1)."""

    def record(self, attempt: dict[str, Any]) -> str:
        attempt_id = attempt.get("id") or new_id("att")
        self.db.upsert(
            "source_attempts",
            ["id"],
            {
                "id": attempt_id,
                "run_id": attempt.get("run_id"),
                "source_id": attempt.get("source_id"),
                "category": attempt.get("category"),
                "status": str(getattr(attempt.get("status"), "value", attempt.get("status"))),
                "latency_ms": attempt.get("latency_ms"),
                "error_code": attempt.get("error_code"),
                "detail": attempt.get("detail"),
                "http_status": attempt.get("http_status"),
                "retries": attempt.get("retries"),
                "as_of_date": attempt.get("as_of_date"),
                "version_hash": attempt.get("version_hash"),
                "confidence": str(
                    getattr(attempt.get("confidence"), "value", attempt.get("confidence"))
                ),
                "retrieval_ts": attempt.get("retrieval_ts") or now(),
            },
        )
        self._refresh_health(attempt.get("source_id"))
        return attempt_id

    def recent(self, limit: int = 200, source_id: str | None = None) -> list[dict[str, Any]]:
        if source_id:
            return self.db.query(
                "SELECT * FROM source_attempts WHERE source_id = ? "
                "ORDER BY retrieval_ts DESC LIMIT ?",
                [source_id, limit],
            )
        return self.db.query(
            "SELECT * FROM source_attempts ORDER BY retrieval_ts DESC LIMIT ?", [limit]
        )

    def health(self) -> list[dict[str, Any]]:
        """Per-source success rate, p95 latency and staleness."""

        rows = self.db.query(
            """
            SELECT source_id,
                   category,
                   COUNT(*)                              AS attempts,
                   SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS successes,
                   AVG(latency_ms)                       AS avg_latency_ms,
                   MAX(retrieval_ts)                     AS last_attempt_at,
                   MAX(CASE WHEN status = 'SUCCESS' THEN retrieval_ts END) AS last_success_at,
                   MAX(CASE WHEN status <> 'SUCCESS' THEN retrieval_ts END) AS last_failure_at,
                   MAX(CASE WHEN status <> 'SUCCESS' THEN error_code END)  AS last_error
            FROM source_attempts
            GROUP BY source_id, category
            ORDER BY source_id
            """
        )
        for row in rows:
            latencies = [
                float(item["latency_ms"])
                for item in self.db.query(
                    """
                    SELECT latency_ms FROM source_attempts
                    WHERE source_id = ? AND latency_ms IS NOT NULL
                    ORDER BY retrieval_ts DESC LIMIT 200
                    """,
                    [row["source_id"]],
                )
            ]
            row["p95_latency_ms"] = _percentile(latencies, 0.95)
            attempts = int(row.get("attempts") or 0)
            successes = int(row.get("successes") or 0)
            row["success_rate"] = (successes / attempts) if attempts else 0.0
            row["staleness_days"] = _staleness_days(row.get("last_success_at"))
        return rows

    def _refresh_health(self, source_id: str | None) -> None:
        if not source_id:
            return
        row = self.db.query_one(
            """
            SELECT COUNT(*) AS attempts,
                   SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS successes,
                   MAX(retrieval_ts) AS last_attempt_at,
                   MAX(CASE WHEN status = 'SUCCESS' THEN retrieval_ts END) AS last_success_at,
                   MAX(CASE WHEN status <> 'SUCCESS' THEN retrieval_ts END) AS last_failure_at,
                   MAX(CASE WHEN status <> 'SUCCESS' THEN error_code END) AS last_error
            FROM source_attempts WHERE source_id = ?
            """,
            [source_id],
        )
        if not row:
            return
        latencies = [
            float(item["latency_ms"])
            for item in self.db.query(
                "SELECT latency_ms FROM source_attempts "
                "WHERE source_id = ? AND latency_ms IS NOT NULL "
                "ORDER BY retrieval_ts DESC LIMIT 200",
                [source_id],
            )
        ]
        attempts = int(row.get("attempts") or 0)
        successes = int(row.get("successes") or 0)
        self.db.upsert(
            "source_health",
            ["id"],
            {
                "id": source_id,
                "source_id": source_id,
                "category": (
                    self.db.query_one(
                        "SELECT category FROM source_attempts WHERE source_id = ? LIMIT 1",
                        [source_id],
                    )
                    or {}
                ).get("category"),
                "bucket_date": now().date(),
                "attempts": attempts,
                "successes": successes,
                "failures": attempts - successes,
                "p95_latency_ms": _percentile(latencies, 0.95),
                "last_success_at": row.get("last_success_at"),
                "last_failure_at": row.get("last_failure_at"),
                "last_error": row.get("last_error"),
                "last_latency_ms": latencies[0] if latencies else None,
                "updated_at": now(),
            },
        )


class CacheRepository(BaseRepository):
    """`cache_entries` — the persistent hot/warm/cold cache."""

    def put(self, entry: dict[str, Any]) -> None:
        self.db.upsert(
            "cache_entries",
            ["cache_key"],
            {
                "cache_key": entry["cache_key"],
                "source_id": entry["source_id"],
                "category": entry.get("category"),
                "tier": entry.get("tier"),
                "value_json": dumps(entry.get("value")),
                "as_of_date": entry.get("as_of_date"),
                "retrieved_at": entry.get("retrieved_at") or now(),
                "expires_at": entry.get("expires_at"),
                "version_hash": entry.get("version_hash"),
                "confidence": entry.get("confidence"),
                "license": entry.get("license"),
                "redistribute": bool(entry.get("redistribute", False)),
                "url": entry.get("url"),
                "bytes": entry.get("bytes"),
            },
        )

    def get(self, cache_key: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM cache_entries WHERE cache_key = ?", [cache_key])
        if row:
            row["value"] = loads(row.get("value_json"))
        return row

    def fresh(self, cache_key: str) -> dict[str, Any] | None:
        row = self.get(cache_key)
        if row and row.get("expires_at") and row["expires_at"] > now():
            return row
        return None

    def stale(self, cache_key: str) -> dict[str, Any] | None:
        return self.get(cache_key)

    def delete(self, cache_key: str) -> None:
        self.db.execute("DELETE FROM cache_entries WHERE cache_key = ?", [cache_key])

    def purge_expired(self) -> int:
        before = int(self.db.scalar("SELECT COUNT(*) FROM cache_entries") or 0)
        self.db.execute("DELETE FROM cache_entries WHERE expires_at < ?", [now()])
        after = int(self.db.scalar("SELECT COUNT(*) FROM cache_entries") or 0)
        return before - after

    def list(self, limit: int = 200, source_id: str | None = None) -> list[dict[str, Any]]:
        if source_id:
            return self.db.query(
                "SELECT * FROM cache_entries WHERE source_id = ? "
                "ORDER BY retrieved_at DESC LIMIT ?",
                [source_id, limit],
            )
        return self.db.query(
            "SELECT * FROM cache_entries ORDER BY retrieved_at DESC LIMIT ?", [limit]
        )

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM cache_entries") or 0)


class DatasetRepository(BaseRepository):
    """`datasets` — the cold-tier artefact registry (bulk downloads)."""

    def record(self, dataset: dict[str, Any]) -> None:
        self.db.upsert(
            "datasets",
            ["id"],
            {
                "id": dataset.get("id") or new_id("ds"),
                "source_id": dataset["source_id"],
                "dataset": dataset["dataset"],
                "content_hash": dataset.get("content_hash"),
                "row_count": dataset.get("row_count"),
                "bytes": dataset.get("bytes"),
                "storage_path": dataset.get("storage_path"),
                "format": dataset.get("format"),
                "retrieved_at": dataset.get("retrieved_at") or now(),
                "notes": dataset.get("notes"),
            },
        )

    def list(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM datasets ORDER BY retrieved_at DESC")

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM datasets") or 0)


class RunRepository(BaseRepository):
    """`valuation_runs`, `valuation_briefs`, `ensembles`, `audit_log` (PRD A7)."""

    def save_run(self, run: dict[str, Any]) -> None:
        self.db.upsert(
            "valuation_runs",
            ["id"],
            {
                "id": run["id"],
                "company_id": run.get("company_id"),
                "company_name": run.get("company_name"),
                "ticker": run.get("ticker"),
                "as_of": run.get("as_of"),
                "assumption_set_id": run.get("assumption_set_id"),
                "engine_version": run.get("engine_version"),
                "dataset_version": run.get("dataset_version"),
                "seed": run.get("seed"),
                "status": str(getattr(run.get("status"), "value", run.get("status"))),
                "created_by": run.get("created_by"),
                "created_at": run.get("created_at") or now(),
                "inputs_hash": run.get("inputs_hash"),
                "methods_json": dumps(run.get("methods")),
                "payload_json": dumps(run.get("payload")),
            },
        )

    def save_briefs(
        self, run_id: str, briefs: list[dict[str, Any]], weights: dict[str, float]
    ) -> int:
        rows = []
        for brief in briefs:
            quantiles = brief.get("quantiles") or {}
            rows.append(
                [
                    new_id("brf"),
                    run_id,
                    brief.get("method"),
                    brief.get("family"),
                    brief.get("value_basis"),
                    brief.get("point"),
                    quantiles.get("p10"),
                    quantiles.get("p25"),
                    quantiles.get("p50"),
                    quantiles.get("p75"),
                    quantiles.get("p90"),
                    brief.get("currency"),
                    bool(brief.get("applicable", True)),
                    brief.get("exclusion_reason"),
                    (brief.get("diagnostics") or {}).get("reliability_score"),
                    brief.get("applicability"),
                    brief.get("data_quality"),
                    weights.get(brief.get("method", ""), 0.0),
                    dumps(brief),
                ]
            )
        if not rows:
            return 0
        self.db.executemany(
            """
            INSERT INTO valuation_briefs
              (id, run_id, method, family, value_basis, point, p10, p25, p50, p75, p90,
               currency, applicable, exclusion_reason, reliability_score, applicability,
               data_quality, weight, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        return len(rows)

    def save_ensemble(self, run_id: str, ensemble: dict[str, Any]) -> None:
        self.db.upsert(
            "ensembles",
            ["id"],
            {
                "id": new_id("ens"),
                "run_id": run_id,
                "algorithm": ensemble.get("algorithm"),
                "point": ensemble.get("point"),
                "p10": ensemble.get("p10"),
                "p25": ensemble.get("p25"),
                "p50": ensemble.get("p50"),
                "p75": ensemble.get("p75"),
                "p90": ensemble.get("p90"),
                "confidence": ensemble.get("confidence"),
                "confidence_band": ensemble.get("confidence_band"),
                "disagreement": ensemble.get("disagreement"),
                "narrative": ensemble.get("narrative"),
                "weights_json": dumps(ensemble.get("method_weights")),
                "payload_json": dumps(ensemble),
            },
        )

    def append_audit(self, record: dict[str, Any]) -> None:
        self.db.upsert(
            "audit_log",
            ["id"],
            {
                "id": new_id("aud"),
                "run_id": record.get("run_id"),
                "actor": record.get("actor"),
                "action": record.get("action"),
                "payload_hash": record.get("payload_hash"),
                "ts": record.get("ts") or now(),
                "payload_json": dumps(record.get("payload")),
            },
        )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.db.query_one("SELECT * FROM valuation_runs WHERE id = ?", [run_id])

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM valuation_runs ORDER BY created_at DESC LIMIT ?", [limit]
        )

    def briefs_for(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM valuation_briefs WHERE run_id = ?", [run_id])
        for row in rows:
            row["payload_json"] = loads(row.get("payload_json"))
        return rows

    def ensemble_for(self, run_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM ensembles WHERE run_id = ?", [run_id])
        if row:
            row["weights_json"] = loads(row.get("weights_json"))
            row["payload_json"] = loads(row.get("payload_json"))
        return row

    def audit_for(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM audit_log WHERE run_id = ? ORDER BY ts", [run_id])
        for row in rows:
            row["payload_json"] = loads(row.get("payload_json"))
        return rows


class AcquisitionRepository(BaseRepository):
    """The per-input acquisition ledger — "what do we have for this company?".

    One row per (company, input): the status of the last attempt, when the data
    was retrieved, how many rows it produced and — crucially — why it failed.
    This is what the UI reads to tell the user that something could not be
    downloaded (PRD FR-1.2, FR-5.1).
    """

    def record(self, acquisition: dict[str, Any]) -> str:
        acquisition_id = acquisition.get("id") or new_id("acq")
        self.db.upsert(
            "data_acquisitions",
            ["id"],
            {
                "id": acquisition_id,
                "company_id": acquisition["company_id"],
                "input_key": acquisition["input_key"],
                "source_id": acquisition.get("source_id"),
                "status": str(
                    getattr(acquisition.get("status"), "value", acquisition.get("status"))
                ),
                "as_of": acquisition.get("as_of"),
                "retrieved_at": acquisition.get("retrieved_at"),
                "age_hours": acquisition.get("age_hours"),
                "rows": acquisition.get("rows"),
                "version_hash": acquisition.get("version_hash"),
                "reason": acquisition.get("reason"),
                "detail": acquisition.get("detail"),
                "updated_at": now(),
            },
        )
        return acquisition_id

    def for_company(self, company_id: str) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM data_acquisitions WHERE company_id = ? ORDER BY input_key",
            [company_id],
        )

    def latest(self, company_id: str, input_key: str) -> dict[str, Any] | None:
        return self.db.query_one(
            "SELECT * FROM data_acquisitions WHERE company_id = ? AND input_key = ?",
            [company_id, input_key],
        )

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM data_acquisitions") or 0)


class RegistryRepository(BaseRepository):
    """`source_registry` — a queryable snapshot of the YAML registry."""

    def snapshot(self, sources: list[dict[str, Any]]) -> int:
        rows = []
        for source in sources:
            rows.append(
                [
                    source["id"],
                    source.get("category"),
                    source.get("access_method"),
                    source.get("endpoint"),
                    source.get("parser"),
                    source.get("priority"),
                    source.get("ttl_class"),
                    (source.get("rate_limit") or {}).get("requests"),
                    (source.get("rate_limit") or {}).get("per_seconds"),
                    (source.get("ttl") or {}).get("hot"),
                    (source.get("ttl") or {}).get("warm"),
                    (source.get("ttl") or {}).get("cold"),
                    source.get("license"),
                    bool(source.get("redistribute", False)),
                    bool(source.get("enabled", True)),
                    bool(source.get("credential", {}).get("required", False)),
                    source.get("credential", {}).get("env"),
                    source.get("credential", {}).get("notes"),
                    now(),
                ]
            )
        if not rows:
            return 0
        self.db.executemany(
            """
            INSERT INTO source_registry
              (id, category, access_method, endpoint, parser, priority, tier, rate_requests,
               rate_seconds, ttl_hot, ttl_warm, ttl_cold, license, redistribute, enabled,
               credential_required, credential_env, credential_notes, snapshot_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
              category = EXCLUDED.category, endpoint = EXCLUDED.endpoint,
              parser = EXCLUDED.parser, priority = EXCLUDED.priority, tier = EXCLUDED.tier,
              rate_requests = EXCLUDED.rate_requests, rate_seconds = EXCLUDED.rate_seconds,
              ttl_hot = EXCLUDED.ttl_hot, ttl_warm = EXCLUDED.ttl_warm,
              ttl_cold = EXCLUDED.ttl_cold,
              license = EXCLUDED.license, redistribute = EXCLUDED.redistribute,
              enabled = EXCLUDED.enabled,
              credential_required = EXCLUDED.credential_required,
              credential_env = EXCLUDED.credential_env,
              credential_notes = EXCLUDED.credential_notes,
              snapshot_at = EXCLUDED.snapshot_at
            """,
            rows,
        )
        return len(rows)

    def list(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM source_registry ORDER BY priority, id")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = q * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _staleness_days(last_success: datetime | None) -> int | None:
    if not last_success:
        return None
    reference = now() - last_success
    if reference.total_seconds() < 0:
        return 0
    return reference.days


class Storage:
    """Facade over the repositories — one object the API and the CLI share."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.companies = CompanyRepository(db)
        self.facts = FactRepository(db)
        self.market = MarketInputRepository(db)
        self.reference = ReferenceDatasetRepository(db)
        self.attempts = AttemptRepository(db)
        self.cache = CacheRepository(db)
        self.datasets = DatasetRepository(db)
        self.runs = RunRepository(db)
        self.registry = RegistryRepository(db)
        self.acquisitions = AcquisitionRepository(db)

    def stats(self) -> dict[str, Any]:
        return {
            "tables": self.db.table_counts(),
            "companies": self.companies.count(),
            "facts": self.facts.count(),
            "reference_rows": self.reference.count(),
            "cache_entries": self.cache.count(),
            "datasets": self.datasets.count(),
            "acquisitions": self.acquisitions.count(),
            "market": self.market.counts(),
            "schema_version": self.db.schema_version,
        }


__all__ = [
    "AcquisitionRepository",
    "AttemptRepository",
    "CacheRepository",
    "CompanyRepository",
    "DatasetRepository",
    "FactRepository",
    "MarketInputRepository",
    "ReferenceDatasetRepository",
    "RegistryRepository",
    "RunRepository",
    "Storage",
    "timedelta",
]
