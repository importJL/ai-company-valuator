"""Ingestion — fetching registered sources and persisting them locally."""

from app.ingest.pipeline import Ingestor, IngestResult

__all__ = ["Ingestor", "IngestResult"]
