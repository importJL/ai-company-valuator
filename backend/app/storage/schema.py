"""Local database schema — the PRD A7 data model, plus the storage-layer tables.

The PRD's A7 model is the contract:

.. code-block:: sql

    companies(id, cik, lei, ticker, name, sector, lifecycle_stage, currency)
    company_tickers(ticker, company_id)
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

VALOR runs **DuckDB** locally (zero-configuration, analytic, single file) and the same
DDL is generated for **Postgres** in production — the PRD's A6 topology puts Postgres on
the provenance/audit tables and DuckDB + Parquet on the cold tier. The local DuckDB file
therefore plays both roles: the transactional tables *and* the cold cache.
"""

from __future__ import annotations

#: Version of the schema; bump to trigger the migration runner.
SCHEMA_VERSION = 5

#: DDL executed on a fresh database. Written to be valid on DuckDB and, with the
#: ``POSTGRES_DDL`` variant below, on PostgreSQL 14+.
DUCKDB_DDL: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS companies (
        id                VARCHAR PRIMARY KEY,
        cik               VARCHAR,
        lei               VARCHAR,
        ticker            VARCHAR,
        name              VARCHAR NOT NULL,
        sector            VARCHAR,
        industry          VARCHAR,
        lifecycle_stage   VARCHAR,
        currency          VARCHAR DEFAULT 'USD',
        fiscal_year_end   VARCHAR,
        country           VARCHAR,
        sic               VARCHAR,
        sic_description   VARCHAR,
        exchange          VARCHAR,
        entity_type       VARCHAR,
        source_id         VARCHAR,
        retrieved_at      TIMESTAMP,
        version_hash      VARCHAR,
        payload_json      VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS company_tickers (
        ticker     VARCHAR PRIMARY KEY,
        company_id VARCHAR NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS securities (
        id                VARCHAR PRIMARY KEY,
        company_id        VARCHAR NOT NULL,
        class             VARCHAR,
        shares_out        DOUBLE,
        liquidation_pref  DOUBLE,
        conversion_terms  VARCHAR,
        currency          VARCHAR,
        source_id         VARCHAR,
        retrieved_at      TIMESTAMP,
        version_hash      VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS financial_facts (
        id             VARCHAR PRIMARY KEY,
        company_id     VARCHAR,
        concept        VARCHAR NOT NULL,
        value          DOUBLE,
        unit           VARCHAR,
        period_start   DATE,
        period_end     DATE,
        form_type      VARCHAR,
        accession_no   VARCHAR,
        fiscal_year    INTEGER,
        fiscal_period  VARCHAR,
        source_id      VARCHAR,
        retrieved_at   TIMESTAMP,
        version_hash   VARCHAR,
        payload_json   VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market_inputs (
        id            VARCHAR PRIMARY KEY,
        series_id     VARCHAR NOT NULL,
        category      VARCHAR,
        as_of         TIMESTAMP,
        value         DOUBLE,
        unit          VARCHAR,
        source_id     VARCHAR,
        retrieved_at  TIMESTAMP,
        ttl_class     VARCHAR,
        version_hash  VARCHAR,
        payload_json  VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS macro_series (
        id            VARCHAR PRIMARY KEY,
        series_id     VARCHAR NOT NULL,
        country       VARCHAR,
        indicator     VARCHAR,
        as_of         DATE,
        value         DOUBLE,
        unit          VARCHAR,
        source_id     VARCHAR,
        retrieved_at  TIMESTAMP,
        version_hash  VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reference_datasets (
        id            VARCHAR PRIMARY KEY,
        dataset       VARCHAR NOT NULL,
        row_label     VARCHAR,
        col_label     VARCHAR,
        value         DOUBLE,
        unit          VARCHAR,
        source_id     VARCHAR,
        retrieved_at  TIMESTAMP,
        version_hash  VARCHAR,
        payload_json  VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_attempts (
        id            VARCHAR PRIMARY KEY,
        run_id        VARCHAR,
        source_id     VARCHAR NOT NULL,
        category      VARCHAR,
        status        VARCHAR NOT NULL,
        latency_ms    DOUBLE,
        error_code    VARCHAR,
        detail        VARCHAR,
        http_status   INTEGER,
        retries       INTEGER,
        as_of_date    DATE,
        version_hash  VARCHAR,
        confidence    VARCHAR,
        retrieval_ts  TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS assumption_sets (
        id           VARCHAR PRIMARY KEY,
        company_id   VARCHAR,
        wacc         DOUBLE,
        cost_of_equity DOUBLE,
        risk_free_rate DOUBLE,
        erp_vintage  VARCHAR,
        tax_rate     DOUBLE,
        terminal_g   DOUBLE,
        beta         DOUBLE,
        seed         INTEGER,
        version      INTEGER,
        created_by   VARCHAR,
        created_at   TIMESTAMP,
        payload_json VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS valuation_runs (
        id                 VARCHAR PRIMARY KEY,
        company_id         VARCHAR,
        company_name       VARCHAR,
        ticker             VARCHAR,
        as_of              DATE,
        assumption_set_id  VARCHAR,
        engine_version     VARCHAR,
        dataset_version    VARCHAR,
        seed               INTEGER,
        status             VARCHAR,
        created_by         VARCHAR,
        created_at         TIMESTAMP,
        inputs_hash        VARCHAR,
        methods_json       VARCHAR,
        payload_json       VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS valuation_briefs (
        id                 VARCHAR PRIMARY KEY,
        run_id             VARCHAR NOT NULL,
        method             VARCHAR NOT NULL,
        family             VARCHAR,
        value_basis        VARCHAR,
        point              DOUBLE,
        p10                DOUBLE,
        p25                DOUBLE,
        p50                DOUBLE,
        p75                DOUBLE,
        p90                DOUBLE,
        currency           VARCHAR,
        applicable         BOOLEAN,
        exclusion_reason   VARCHAR,
        reliability_score  DOUBLE,
        applicability      DOUBLE,
        data_quality       DOUBLE,
        weight             DOUBLE,
        payload_json       VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ensembles (
        id              VARCHAR PRIMARY KEY,
        run_id          VARCHAR NOT NULL,
        algorithm       VARCHAR,
        point           DOUBLE,
        p10             DOUBLE,
        p25             DOUBLE,
        p50             DOUBLE,
        p75             DOUBLE,
        p90             DOUBLE,
        confidence      DOUBLE,
        confidence_band VARCHAR,
        disagreement    DOUBLE,
        narrative       VARCHAR,
        weights_json    VARCHAR,
        payload_json    VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_log (
        id            VARCHAR PRIMARY KEY,
        run_id        VARCHAR,
        actor         VARCHAR,
        action        VARCHAR,
        payload_hash  VARCHAR,
        ts            TIMESTAMP,
        payload_json  VARCHAR
    )
    """,
    # --- storage-layer tables ------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS cache_entries (
        cache_key    VARCHAR PRIMARY KEY,
        source_id    VARCHAR NOT NULL,
        category     VARCHAR,
        tier         VARCHAR,
        value_json   VARCHAR,
        as_of_date   DATE,
        retrieved_at TIMESTAMP,
        expires_at   TIMESTAMP,
        version_hash VARCHAR,
        confidence   VARCHAR,
        license      VARCHAR,
        redistribute BOOLEAN DEFAULT FALSE,
        url          VARCHAR,
        bytes        BIGINT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS datasets (
        id            VARCHAR PRIMARY KEY,
        source_id     VARCHAR NOT NULL,
        dataset       VARCHAR NOT NULL,
        content_hash  VARCHAR,
        row_count     BIGINT,
        bytes         BIGINT,
        storage_path  VARCHAR,
        format        VARCHAR,
        retrieved_at  TIMESTAMP,
        notes         VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_health (
        id                 VARCHAR PRIMARY KEY,
        source_id          VARCHAR NOT NULL,
        category           VARCHAR,
        bucket_date        DATE,
        attempts           BIGINT DEFAULT 0,
        successes          BIGINT DEFAULT 0,
        failures           BIGINT DEFAULT 0,
        p95_latency_ms     DOUBLE,
        last_success_at    TIMESTAMP,
        last_failure_at    TIMESTAMP,
        last_error         VARCHAR,
        last_latency_ms    DOUBLE,
        updated_at         TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS data_acquisitions (
        id            VARCHAR PRIMARY KEY,
        company_id    VARCHAR NOT NULL,
        input_key     VARCHAR NOT NULL,
        source_id     VARCHAR,
        status        VARCHAR NOT NULL,
        as_of         DATE,
        retrieved_at  TIMESTAMP,
        age_hours     DOUBLE,
        rows          BIGINT,
        version_hash  VARCHAR,
        reason        VARCHAR,
        detail        VARCHAR,
        updated_at    TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_registry (
        id            VARCHAR PRIMARY KEY,
        category      VARCHAR,
        access_method VARCHAR,
        endpoint      VARCHAR,
        parser        VARCHAR,
        priority      INTEGER,
        tier          VARCHAR,
        rate_requests INTEGER,
        rate_seconds  DOUBLE,
        ttl_hot       INTEGER,
        ttl_warm      INTEGER,
        ttl_cold      INTEGER,
        license       VARCHAR,
        redistribute  BOOLEAN,
        enabled       BOOLEAN,
        credential_required BOOLEAN DEFAULT FALSE,
        credential_env      VARCHAR,
        credential_notes    VARCHAR,
        snapshot_at  TIMESTAMP
    )
    """,
)

#: Indexes. DuckDB creates them lazily on first use; Postgres wants them upfront.
INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_facts_company ON financial_facts (company_id, concept)",
    "CREATE INDEX IF NOT EXISTS idx_facts_concept ON financial_facts (concept)",
    "CREATE INDEX IF NOT EXISTS idx_market_series ON market_inputs (series_id, as_of)",
    "CREATE INDEX IF NOT EXISTS idx_macro_series ON macro_series (series_id, as_of)",
    "CREATE INDEX IF NOT EXISTS idx_attempts_source ON source_attempts (source_id, retrieval_ts)",
    "CREATE INDEX IF NOT EXISTS idx_attempts_run ON source_attempts (run_id)",
    "CREATE INDEX IF NOT EXISTS idx_briefs_run ON valuation_briefs (run_id)",
    "CREATE INDEX IF NOT EXISTS idx_cache_expiry ON cache_entries (expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_cache_source ON cache_entries (source_id)",
)

#: The Postgres variant of the A7 model (production topology, PRD A6).
POSTGRES_DDL: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS companies (
        id VARCHAR PRIMARY KEY, cik VARCHAR, lei VARCHAR, ticker VARCHAR,
        name VARCHAR NOT NULL, sector VARCHAR, industry VARCHAR,
        lifecycle_stage VARCHAR, currency VARCHAR DEFAULT 'USD',
        fiscal_year_end VARCHAR, country VARCHAR, source_id VARCHAR,
        retrieved_at TIMESTAMPTZ, version_hash VARCHAR, payload_json JSONB
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS company_tickers (
        ticker VARCHAR PRIMARY KEY, company_id VARCHAR NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS securities (
        id VARCHAR PRIMARY KEY, company_id VARCHAR NOT NULL, class VARCHAR,
        shares_out DOUBLE PRECISION, liquidation_pref DOUBLE PRECISION,
        conversion_terms VARCHAR, currency VARCHAR, source_id VARCHAR,
        retrieved_at TIMESTAMPTZ, version_hash VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS financial_facts (
        id VARCHAR PRIMARY KEY, company_id VARCHAR, concept VARCHAR NOT NULL,
        value DOUBLE PRECISION, unit VARCHAR, period_start DATE, period_end DATE,
        form_type VARCHAR, accession_no VARCHAR, fiscal_year INTEGER,
        fiscal_period VARCHAR, source_id VARCHAR, retrieved_at TIMESTAMPTZ,
        version_hash VARCHAR, payload_json JSONB
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market_inputs (
        id VARCHAR PRIMARY KEY, series_id VARCHAR NOT NULL, category VARCHAR,
        as_of TIMESTAMPTZ, value DOUBLE PRECISION, unit VARCHAR, source_id VARCHAR,
        retrieved_at TIMESTAMPTZ, ttl_class VARCHAR, version_hash VARCHAR,
        payload_json JSONB
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_attempts (
        id VARCHAR PRIMARY KEY, run_id VARCHAR, source_id VARCHAR NOT NULL,
        category VARCHAR, status VARCHAR NOT NULL, latency_ms DOUBLE PRECISION,
        error_code VARCHAR, detail VARCHAR, http_status INTEGER, retries INTEGER,
        as_of_date DATE, version_hash VARCHAR, confidence VARCHAR,
        retrieval_ts TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_log (
        id VARCHAR PRIMARY KEY, run_id VARCHAR, actor VARCHAR, action VARCHAR,
        payload_hash VARCHAR, ts TIMESTAMPTZ, payload_json JSONB
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cache_entries (
        cache_key VARCHAR PRIMARY KEY, source_id VARCHAR NOT NULL, category VARCHAR,
        tier VARCHAR, value_json JSONB, as_of_date DATE, retrieved_at TIMESTAMPTZ,
        expires_at TIMESTAMPTZ, version_hash VARCHAR, confidence VARCHAR,
        license VARCHAR, redistribute BOOLEAN DEFAULT FALSE, url VARCHAR,
        bytes BIGINT
    )
    """,
)


#: Statements that bring an existing database up to the current schema.
#: DuckDB's ``CREATE TABLE IF NOT EXISTS`` does not add columns, so the added
#: ones are applied separately.
MIGRATIONS: tuple[str, ...] = (
    "ALTER TABLE companies ADD COLUMN IF NOT EXISTS sic VARCHAR",
    "ALTER TABLE companies ADD COLUMN IF NOT EXISTS sic_description VARCHAR",
    "ALTER TABLE companies ADD COLUMN IF NOT EXISTS exchange VARCHAR",
    "ALTER TABLE companies ADD COLUMN IF NOT EXISTS entity_type VARCHAR",
)
