"""Local storage layer — the DuckDB database, its schema and the repositories.

The PRD's A6 topology puts Postgres on the provenance/audit tables and DuckDB +
Parquet on the cold tier. The local deployment uses a single DuckDB file for
both roles; :meth:`app.storage.database.Database.postgres_ddl` emits the
production DDL for the same model.
"""

from app.storage.database import Database, dumps, loads, new_id, now
from app.storage.repository import (
    AttemptRepository,
    CacheRepository,
    CompanyRepository,
    DatasetRepository,
    FactRepository,
    MarketInputRepository,
    ReferenceDatasetRepository,
    RegistryRepository,
    RunRepository,
    Storage,
)
from app.storage.schema import DUCKDB_DDL, INDEXES, POSTGRES_DDL, SCHEMA_VERSION

__all__ = [
    "AttemptRepository",
    "CacheRepository",
    "CompanyRepository",
    "DUCKDB_DDL",
    "Database",
    "DatasetRepository",
    "FactRepository",
    "INDEXES",
    "MarketInputRepository",
    "POSTGRES_DDL",
    "ReferenceDatasetRepository",
    "RegistryRepository",
    "RunRepository",
    "SCHEMA_VERSION",
    "Storage",
    "dumps",
    "loads",
    "new_id",
    "now",
]
