"""Runtime configuration.

Secrets may be supplied through the process environment or the local backend
``.env`` file; they are never logged (PRD NFR-4).
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent
ENV_FILE = BACKEND_ROOT / ".env"


def get_env_value(name: str) -> str | None:
    """Resolve a value from the process environment, then the local env file."""

    if name in os.environ:
        return os.environ[name]
    value = dotenv_values(ENV_FILE).get(name)
    return value if isinstance(value, str) else None


class Settings(BaseSettings):
    """Environment-driven settings (``VALOR_*`` prefix)."""

    model_config = SettingsConfigDict(env_prefix="VALOR_", env_file=ENV_FILE, extra="ignore")

    app_name: str = "VALOR"
    version: str = "0.1.0"
    debug: bool = False

    # --- API -----------------------------------------------------------
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # --- Storage -------------------------------------------------------
    postgres_dsn: str | None = Field(
        default=None, description="Postgres DSN for provenance/audit tables (PRD A7)."
    )
    redis_dsn: str | None = Field(default=None, description="Redis DSN for hot/warm cache tiers.")
    duckdb_path: str = Field(
        default=str(BACKEND_ROOT / "var" / "cold.duckdb"),
        description="DuckDB file backing the cold tier (DuckDB + Parquet, PRD A6).",
    )
    parquet_dir: str = Field(default=str(BACKEND_ROOT / "var" / "parquet"))
    data_dir: str = Field(default=str(BACKEND_ROOT / "var" / "data"))

    # --- Upstream credentials (never logged) ---------------------------
    fred_api_key: str | None = None
    edgar_user_agent: str = "VALOR/0.1 (research@example.com)"
    sec_rate_limit_per_second: float = 10.0

    # --- Domain defaults ----------------------------------------------
    default_currency: str = "USD"
    base_url: str = "http://localhost:8000"
    registry_path: str = Field(default=str(BACKEND_ROOT / "app" / "data" / "sources.yaml"))

    @property
    def has_persistent_store(self) -> bool:
        return bool(self.postgres_dsn) or bool(self.redis_dsn)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def redact(value: str | None) -> str:
    """Mask a secret for logging (PRD NFR-4)."""

    if not value:
        return "<unset>"
    if len(value) <= 6:
        return "***"
    return f"{value[:2]}***{value[-2:]}"
