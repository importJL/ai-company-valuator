"""Command-line ingestion — ``python -m app.ingest.cli``.

Commands
--------
``list``     show every registered source, its credential requirement and whether
             the credential is present
``sync``     fetch one source, or the standard seed set, and store the result
``bulk``     stream a bulk archive to the cold tier and register the artefact
``stats``    row counts per table
``health``   per-source success rate, p95 latency and staleness
``sql``      run a read-only query against the local database
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from app.config import get_settings
from app.data.cache import CacheManager
from app.data.ratelimit import RateLimitGovernor
from app.data.registry import get_registry
from app.ingest.pipeline import Ingestor
from app.schemas.provenance import TtlClass
from app.storage.cache_store import DatabaseTier
from app.storage.database import Database
from app.storage.repository import Storage

#: The default seed set — one real pull from every live source.
#: The subject company is Apple (CIK 0000320193).
SEED_JOBS: tuple[tuple[str, str], ...] = (
    ("sec_ticker_map", ""),
    ("edgar_submissions_api", "cik=0000320193"),
    ("edgar_companyfacts_api", "cik=0000320193"),
    ("edgar_companyconcept", "cik=0000320193;concept=Revenues"),
    ("edgar_frames", "concept=Revenues;frame=CY2024"),
    ("treasury_par_yield_curve", ""),
    ("treasury_real_yield_curve", ""),
    ("treasury_bill_rates", ""),
    ("market_quote", "AAPL"),
    ("worldbank_macro", "country=USA;indicator=NY.GDP.MKTP.CD"),
    ("worldbank_carbon", "country=USA;indicator=EN.GHG.CO2.PC.CE.AR5"),
    ("frankfurter_fx", "base=USD;quotes=EUR,GBP,JPY,CHF"),
    ("coingecko_market", "bitcoin"),
    ("defillama_protocol", "aave-v3"),
    ("damodaran_erp", ""),
    ("damodaran_industry_betas", ""),
    ("damodaran_country_risk", ""),
    ("damodaran_industry_multiples", ""),
    ("fama_french_factors", ""),
    ("epa_ghgrp", ""),
)


def _storage(settings) -> tuple[Database, Storage]:  # noqa: ANN001
    db = Database(settings.duckdb_path).connect()
    db.ensure_schema()
    return db, Storage(db)


def _ingestor(settings, storage: Storage) -> Ingestor:  # noqa: ANN001
    cache = CacheManager(
        hot=DatabaseTier(storage.cache, TtlClass.HOT),
        warm=DatabaseTier(storage.cache, TtlClass.WARM),
        cold=DatabaseTier(storage.cache, TtlClass.COLD),
    )
    return Ingestor(
        registry=get_registry(),
        storage=storage,
        cache=cache,
        governor=RateLimitGovernor(),
        user_agent=settings.edgar_user_agent,
        data_dir=Path(settings.parquet_dir),
    )


def _credential_overrides() -> dict[str, str]:
    settings = get_settings()
    return {"VALOR_EDGAR_USER_AGENT": settings.edgar_user_agent}


def cmd_list(args: argparse.Namespace) -> int:
    registry = get_registry()
    print(f"{'source':34s} {'category':22s} {'access':14s} {'tier':6s} credential")
    print("-" * 110)
    for source in registry:
        credential = source.credential
        overrides = _credential_overrides()
        present = credential.is_present() or bool(overrides.get(credential.env or ""))
        if credential.required:
            state = f"REQUIRED {credential.env or ''} {'✓ present' if present else '✗ missing'}"
        elif credential.env:
            state = f"optional  {credential.env} {'✓ present' if present else '— not set'}"
        else:
            state = "none"
        print(
            f"{source.id:34s} {source.category:22s} {source.access_method.value:14s} "
            f"{source.ttl_class.value:6s} {state}"
        )
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    settings = get_settings()
    db, storage = _storage(settings)
    ingestor = _ingestor(settings, storage)

    if args.source:
        jobs = [(args.source, args.key or "")]
    else:
        jobs = list(SEED_JOBS)

    results = asyncio.run(ingestor.ingest_many(jobs, company_id=args.company_id, force=args.force))

    print(f"\n{'source':34s} {'status':14s} {'rows':>6s} {'latency':>10s}  detail")
    print("-" * 110)
    for result in results:
        print(
            f"{result.source_id:34s} {result.status.value:14s} "
            f"{result.total_rows:>6d} {result.latency_ms:>9.0f}ms "
            f" {(result.detail or '')[:44]}"
        )

    storage.registry.snapshot(_registry_rows())
    print("\nstorage stats:")
    print(json.dumps(storage.stats()["tables"], indent=2))
    db.close()
    return 0 if all(result.ok or result.status.value == "SKIPPED" for result in results) else 1


def cmd_bulk(args: argparse.Namespace) -> int:
    settings = get_settings()
    db, storage = _storage(settings)
    ingestor = _ingestor(settings, storage)
    result = asyncio.run(ingestor.ingest_bulk(args.source, max_bytes=args.max_bytes))
    print(json.dumps(result.as_dict(), indent=2, default=str))
    db.close()
    return 0 if result.ok else 1


def cmd_stats(args: argparse.Namespace) -> int:
    settings = get_settings()
    db, storage = _storage(settings)
    print(json.dumps(storage.stats(), indent=2, default=str))
    db.close()
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    settings = get_settings()
    db, storage = _storage(settings)
    rows = storage.attempts.health()
    if not rows:
        print("no attempts recorded yet")
    print(
        f"{'source':34s} {'attempts':>8s} {'success':>8s} {'rate':>7s} "
        f"{'p95 ms':>9s} {'stale days':>11s}"
    )
    print("-" * 90)
    for row in rows:
        print(
            f"{row['source_id']:34s} {int(row.get('attempts') or 0):>8d} "
            f"{int(row.get('successes') or 0):>8d} {row.get('success_rate', 0):>6.1%} "
            f"{(row.get('p95_latency_ms') or 0):>9.0f} {str(row.get('staleness_days')):>11s}"
        )
    db.close()
    return 0


def cmd_sql(args: argparse.Namespace) -> int:
    settings = get_settings()
    db, storage = _storage(settings)
    rows = db.query(args.query)
    for row in rows:
        print(json.dumps(row, default=str))
    db.close()
    return 0


def _registry_rows() -> list[dict]:
    from app.data.registry import describe

    return describe(get_registry(), credential_overrides=_credential_overrides())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.ingest.cli", description="VALOR data ingestion")
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list", help="list the registry and credential requirements")
    listing.set_defaults(func=cmd_list)

    sync = sub.add_parser("sync", help="fetch sources and store them")
    sync.add_argument("--source", help="a single source id")
    sync.add_argument("--key", help="the key for that source")
    sync.add_argument("--company-id", default="cik_0000320193")
    sync.add_argument("--force", action="store_true", help="ignore the cache")
    sync.set_defaults(func=cmd_sync)

    bulk = sub.add_parser("bulk", help="stream a bulk archive to the cold tier")
    bulk.add_argument("--source", required=True)
    bulk.add_argument(
        "--max-bytes",
        type=int,
        default=2 * 1024 * 1024 * 1024,
        help="byte cap for the streamed archive (the SEC companyfacts.zip is ~1.5 GB)",
    )
    bulk.set_defaults(func=cmd_bulk)

    stats = sub.add_parser("stats", help="row counts per table")
    stats.set_defaults(func=cmd_stats)

    health = sub.add_parser("health", help="per-source health metrics")
    health.set_defaults(func=cmd_health)

    sql = sub.add_parser("sql", help="run a read-only query")
    sql.add_argument("query")
    sql.set_defaults(func=cmd_sql)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
