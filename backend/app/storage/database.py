"""Database access — a single DuckDB file for the local deployment.

Why DuckDB locally (PRD A6 lists Postgres + DuckDB/Parquet):

* zero configuration — one file, no server, no credentials;
* columnar and analytic — the cold tier is a cache of fetched payloads, which is a
  scan-and-aggregate workload;
* the same DDL is generated for Postgres for production, so the schema does not fork.

The connection is shared behind an ``RLock``: DuckDB connections are not safe for
concurrent use, and the FastAPI event loop plus its thread pool would otherwise
interleave writes.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from app.storage.schema import (
    DUCKDB_DDL,
    INDEXES,
    MIGRATIONS,
    POSTGRES_DDL,
    SCHEMA_VERSION,
)

logger = logging.getLogger("valor.storage")


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Database:
    """A thin, thread-safe wrapper over a DuckDB connection."""

    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        self.path = Path(path)
        self.read_only = read_only
        self._lock = threading.RLock()
        self._connection: duckdb.DuckDBPyConnection | None = None
        self._schema_version = 0

    # -- lifecycle -------------------------------------------------------
    def connect(self) -> Database:
        if self._connection is not None:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = duckdb.connect(str(self.path), read_only=self.read_only)
        logger.info("duckdb connected: %s", self.path)
        return self

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def __enter__(self) -> Database:
        return self.connect()

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def connection(self) -> duckdb.DuckDBPyConnection:
        if self._connection is None:
            self.connect()
        assert self._connection is not None
        return self._connection

    # -- schema ----------------------------------------------------------
    def ensure_schema(self) -> int:
        """Create the tables and indexes if they are missing; returns the version."""

        with self._lock:
            for statement in DUCKDB_DDL:
                self.connection.execute(statement)
            for statement in MIGRATIONS:
                try:
                    self.connection.execute(statement)
                except Exception as exc:  # noqa: BLE001 - already applied
                    logger.debug("migration skipped: %s", exc)
            for statement in INDEXES:
                try:
                    self.connection.execute(statement)
                except Exception as exc:  # noqa: BLE001 - DuckDB indexes are best-effort
                    logger.debug("index skipped: %s", exc)
            self._schema_version = SCHEMA_VERSION
            logger.info("schema ready (version %d) at %s", SCHEMA_VERSION, self.path)
            return SCHEMA_VERSION

    def postgres_ddl(self) -> list[str]:
        """The production (Postgres) DDL for the same model."""

        return [statement.strip() for statement in POSTGRES_DDL]

    @property
    def schema_version(self) -> int:
        return self._schema_version

    # -- execution -------------------------------------------------------
    def execute(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        with self._lock:
            if params:
                return self.connection.execute(sql, list(params))
            return self.connection.execute(sql)

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> int:
        payload = [list(row) for row in rows]
        if not payload:
            return 0
        with self._lock:
            self.connection.executemany(sql, payload)
        return len(payload)

    def query(self, sql: str, params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        """Run a query and return a list of dicts."""

        with self._lock:
            result = (
                self.connection.execute(sql, list(params))
                if params
                else self.connection.execute(sql)
            )
            columns = [description[0] for description in result.description]
            return [dict(zip(columns, row, strict=False)) for row in result.fetchall()]

    def query_one(self, sql: str, params: Sequence[Any] | None = None) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        with self._lock:
            result = (
                self.connection.execute(sql, list(params))
                if params
                else self.connection.execute(sql)
            )
            row = result.fetchone()
            return row[0] if row else None

    @contextmanager
    def transaction(self) -> Iterator[Database]:
        """Explicit transaction; DuckDB autocommits, so this is a marker for clarity."""

        with self._lock:
            self.connection.execute("BEGIN TRANSACTION")
            try:
                yield self
            except Exception:
                self.connection.execute("ROLLBACK")
                raise
            else:
                self.connection.execute("COMMIT")

    # -- helpers ---------------------------------------------------------
    def table_counts(self) -> dict[str, int]:
        """Row counts for every table — the `/data/stats` payload."""

        rows = self.query(
            """
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'main' ORDER BY table_name
            """
        )
        counts: dict[str, int] = {}
        for row in rows:
            name = row["table_name"]
            try:
                counts[name] = int(self.scalar(f'SELECT COUNT(*) FROM "{name}"') or 0)
            except Exception:  # noqa: BLE001 - views/other objects
                continue
        return counts

    def upsert(self, table: str, keys: Sequence[str], row: dict[str, Any]) -> None:
        """Insert or replace one row by primary key."""

        columns = list(row.keys())
        placeholders = ", ".join("?" for _ in columns)
        column_sql = ", ".join(f'"{column}"' for column in columns)
        values = [row[column] for column in columns]
        conflict = ", ".join(f'"{key}"' for key in keys)
        self.execute(
            f'INSERT INTO "{table}" ({column_sql}) VALUES ({placeholders}) '
            f"ON CONFLICT ({conflict}) DO UPDATE SET "
            + ", ".join(
                f'"{column}" = EXCLUDED."{column}"' for column in columns if column not in keys
            ),
            values,
        )


def json_default(value: Any) -> Any:
    """JSON encoder used for the ``*_json`` columns."""

    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return str(value)


def dumps(payload: Any) -> str | None:
    """Serialise a payload for a JSON column (``None`` stays ``None``)."""

    if payload is None:
        return None
    return json.dumps(payload, default=json_default, sort_keys=True)


def loads(payload: str | None) -> Any:
    if not payload:
        return None
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        return None


def new_id(prefix: str) -> str:
    """Readable, collision-resistant identifier."""

    import uuid

    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def now() -> datetime:
    return _utc_now()
