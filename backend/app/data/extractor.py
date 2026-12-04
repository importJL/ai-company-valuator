"""Extraction abstraction — the single seam between the registry and the network.

Every source in ``sources.yaml`` is reached through an *extractor*: a small object
that knows how to turn ``(source_spec, request_key)`` into an
:class:`ExtractOutcome`. Parsers are selected by the registry's ``parser`` field,
so adding a vendor never touches the cascade logic.

The base HTTP extractor owns:

* the **declared User-Agent** (the SEC refuses traffic without one);
* **credential injection** — an API key from the environment, sent as a header,
  a query parameter or a bearer token, exactly as the registry declares;
* **streaming with a byte cap** for bulk archives (the EDGAR ``companyfacts.zip``
  is gigabytes and must never be buffered in memory);
* status-code mapping and latency measurement.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import math
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Protocol

from app.config import get_env_value
from app.data.registry import SourceSpec
from app.schemas.provenance import SourceAttemptStatus

#: Hard cap for in-memory payloads (bulk sources stream to disk instead).
DEFAULT_MAX_BYTES = 64 * 1024 * 1024


@dataclass(slots=True)
class ExtractOutcome:
    """Result of one extraction attempt."""

    status: SourceAttemptStatus
    value: Any = None
    as_of_date: date | None = None
    unit: str | None = None
    http_status: int | None = None
    error_code: str | None = None
    detail: str | None = None
    raw: Any = None
    latency_ms: float = 0.0
    retries: int = 0
    bytes: int = 0
    retry_after_seconds: float | None = None
    content_hash: str | None = None
    storage_path: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status is SourceAttemptStatus.SUCCESS

    @classmethod
    def not_found(cls, detail: str = "no data for key") -> ExtractOutcome:
        return cls(status=SourceAttemptStatus.NOT_FOUND, error_code="NOT_FOUND", detail=detail)

    @classmethod
    def malformed(cls, detail: str) -> ExtractOutcome:
        return cls(status=SourceAttemptStatus.MALFORMED, error_code="MALFORMED", detail=detail)

    @classmethod
    def rate_limited(cls, detail: str = "429") -> ExtractOutcome:
        return cls(
            status=SourceAttemptStatus.RATE_LIMITED, error_code="RATE_LIMITED", detail=detail
        )

    @classmethod
    def too_large(cls, detail: str) -> ExtractOutcome:
        return cls(status=SourceAttemptStatus.ERROR, error_code="TOO_LARGE", detail=detail)


class SourceExtractor(Protocol):
    """Protocol implemented by every extractor."""

    name: str

    async def extract(self, source: SourceSpec, key: str) -> ExtractOutcome: ...


class HttpExtractor:
    """Base HTTP extractor."""

    name = "http"
    RequestLimiter = Callable[[SourceSpec], Awaitable[None]]

    def __init__(
        self,
        *,
        timeout: float = 60.0,
        user_agent: str = "VALOR/0.1",
        max_bytes: int = DEFAULT_MAX_BYTES,
        stream_to: Path | None = None,
        credential_values: dict[str, str] | None = None,
    ) -> None:
        self.timeout = timeout
        self.user_agent = user_agent
        self.max_bytes = max_bytes
        self.stream_to = stream_to
        #: Values that satisfy a credential declaration without an environment
        #: variable — e.g. the declared SEC User-Agent, which the application
        #: supplies from its settings rather than from a secret store.
        self.credential_values = credential_values or {}
        self.request_limiter: HttpExtractor.RequestLimiter | None = None

    def set_request_limiter(self, limiter: RequestLimiter) -> None:
        """Set a hook called immediately before every outbound HTTP request."""

        self.request_limiter = limiter

    # -- credentials -----------------------------------------------------
    def credential_headers(self, source: SourceSpec) -> dict[str, str]:
        """Headers required by the source's credential declaration."""

        credential = source.credential
        if not credential.header or not credential.env:
            return {}
        value = self._credential_value(credential.env)
        if not value:
            return {}
        if credential.scheme == "Bearer":
            return {credential.header: f"Bearer {value}"}
        return {credential.header: value}

    def credential_params(self, source: SourceSpec) -> dict[str, str]:
        """Query parameters required by the source's credential declaration."""

        credential = source.credential
        if not credential.query or not credential.env:
            return {}
        value = self._credential_value(credential.env)
        return {credential.query: value} if value else {}

    def missing_credential(self, source: SourceSpec) -> str | None:
        """Return the reason the source cannot be fetched, or ``None``."""

        credential = source.credential
        if not credential.required:
            return None
        if credential.env and self._credential_value(credential.env):
            return None
        return credential.missing_message()

    def _credential_value(self, env: str) -> str | None:
        """The value for a credential: an override first, then the environment."""

        if env in self.credential_values:
            return self.credential_values[env]
        return get_env_value(env)

    # -- transport -------------------------------------------------------
    async def fetch(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> tuple[int, bytes, str | None, dict[str, str]]:
        import httpx

        merged = {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "*/*",
            **(headers or {}),
        }
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            response = await client.get(url, headers=merged, params=params or None)
            declared = response.headers.get("content-length")
            if declared and int(declared) > self.max_bytes:
                raise PayloadTooLarge(
                    f"content-length {declared} exceeds the {self.max_bytes} byte cap"
                )
            response_headers = {name.lower(): value for name, value in response.headers.items()}
            return response.status_code, response.content, response.text, response_headers

    async def fetch_to_file(
        self,
        url: str,
        target: Path,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        max_bytes: int | None = None,
    ) -> tuple[int, Path, int]:
        """Stream a large payload to disk with a byte cap."""

        import httpx

        limit = max_bytes if max_bytes is not None else self.max_bytes
        merged = {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "*/*",
            **(headers or {}),
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            async with client.stream("GET", url, headers=merged, params=params or None) as response:
                if response.status_code >= 400:
                    await response.aread()
                    return response.status_code, target, 0
                with target.open("wb") as handle:
                    async for chunk in response.aiter_bytes():
                        written += len(chunk)
                        if written > limit:
                            handle.close()
                            raise PayloadTooLarge(
                                f"stream exceeded the {limit} byte cap at {written} bytes"
                            )
                        handle.write(chunk)
        return response.status_code, target, written

    # -- execution -------------------------------------------------------
    async def extract(self, source: SourceSpec, key: str) -> ExtractOutcome:
        started = time.perf_counter()

        missing = self.missing_credential(source)
        if missing:
            return ExtractOutcome(
                status=SourceAttemptStatus.ERROR,
                error_code="CREDENTIAL_MISSING",
                detail=missing,
                latency_ms=(time.perf_counter() - started) * 1000,
            )

        url = self.build_url(source, key)
        headers = self.credential_headers(source)
        params = self.credential_params(source)

        try:
            if self.request_limiter is not None:
                await self.request_limiter(source)
            status, body, text, response_headers = await self.fetch(
                url, headers=headers, params=params
            )
        except PayloadTooLarge as exc:
            return ExtractOutcome(
                status=SourceAttemptStatus.ERROR,
                error_code="TOO_LARGE",
                detail=str(exc),
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        except Exception as exc:  # noqa: BLE001 - classify below
            if _is_timeout(exc):
                return ExtractOutcome(
                    status=SourceAttemptStatus.TIMEOUT,
                    error_code="TIMEOUT",
                    detail=f"timeout after {self.timeout}s",
                    latency_ms=(time.perf_counter() - started) * 1000,
                )
            return ExtractOutcome(
                status=SourceAttemptStatus.ERROR,
                error_code="NETWORK",
                detail=f"{type(exc).__name__}: {exc}",
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        latency = (time.perf_counter() - started) * 1000
        mapped = self.map_status(status, body)
        if mapped is not None:
            mapped.latency_ms = latency
            mapped.http_status = status
            mapped.bytes = len(body)
            if status == 429:
                mapped.retry_after_seconds = _retry_after_seconds(
                    response_headers.get("retry-after")
                )
            return mapped

        try:
            outcome = self.parse(source, key, body, text)
        except Exception as exc:  # noqa: BLE001 - any parse failure is "malformed"
            return ExtractOutcome(
                status=SourceAttemptStatus.MALFORMED,
                http_status=status,
                error_code="MALFORMED",
                detail=f"parse error: {exc}",
                latency_ms=latency,
                bytes=len(body),
            )
        outcome.latency_ms = latency
        outcome.http_status = status
        outcome.bytes = len(body)
        return outcome

    def map_status(self, status: int, body: bytes) -> ExtractOutcome | None:
        """Translate a non-2xx response into an outcome (``None`` means "continue")."""

        if status == 404:
            return ExtractOutcome(
                status=SourceAttemptStatus.NOT_FOUND,
                http_status=404,
                error_code="NOT_FOUND",
                detail="HTTP 404",
            )
        if status == 429:
            return ExtractOutcome(
                status=SourceAttemptStatus.RATE_LIMITED,
                http_status=429,
                error_code="RATE_LIMITED",
                detail="HTTP 429 — rate limited",
            )
        if status == 403:
            return ExtractOutcome(
                status=SourceAttemptStatus.ERROR,
                http_status=403,
                error_code="FORBIDDEN",
                detail="HTTP 403 — check the User-Agent / fair-access policy",
            )
        if status == 401:
            return ExtractOutcome(
                status=SourceAttemptStatus.ERROR,
                http_status=401,
                error_code="UNAUTHORIZED",
                detail="HTTP 401 — missing or invalid credential",
            )
        if status >= 400:
            return ExtractOutcome(
                status=SourceAttemptStatus.ERROR,
                http_status=status,
                error_code=f"HTTP_{status}",
                detail=f"HTTP {status}",
            )
        return None

    # -- to implement ----------------------------------------------------
    def build_url(self, source: SourceSpec, key: str) -> str:
        """Render the endpoint template.

        A key may be a plain value (``"AAPL"``) or a parameter string
        (``"cik=0000320193;concept=Revenues"``). A plain value is bound to the
        first placeholder the endpoint declares.
        """

        params = self._key_params(key)
        placeholders = re.findall(r"\{(\w+)\}", source.endpoint)
        if placeholders:
            for placeholder in placeholders:
                if placeholder not in params:
                    params[placeholder] = key
                    break
        return source.endpoint.format(key=key, **params)

    @staticmethod
    def _key_params(key: str) -> dict[str, str]:
        """Split ``a=b;c=d`` style keys into template parameters."""

        params: dict[str, str] = {}
        for part in key.split(";"):
            if "=" in part:
                name, _, value = part.partition("=")
                params[name.strip()] = value.strip()
        return params

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        raise NotImplementedError


def _is_timeout(exc: Exception) -> bool:
    """True for both the builtin and the httpx timeout errors."""

    if isinstance(exc, TimeoutError):
        return True
    name = type(exc).__name__.lower()
    return "timeout" in name


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        seconds = (retry_at - datetime.now(UTC)).total_seconds()
    if not math.isfinite(seconds):
        return None
    return max(0.0, seconds)


class PayloadTooLarge(Exception):
    """Raised when a payload exceeds the configured byte cap."""


class JsonExtractor(HttpExtractor):
    """Parses a JSON payload."""

    name = "json"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid JSON: {exc}")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=payload,
            as_of_date=datetime.now(UTC).date(),
            raw=payload,
        )


class CsvExtractor(HttpExtractor):
    """Parses a CSV payload; the first data row is the value."""

    name = "csv"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            decoded = body.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            return ExtractOutcome.malformed(f"invalid utf-8: {exc}")
        reader = csv.DictReader(io.StringIO(decoded))
        rows = [row for row in reader if any(value for value in row.values())]
        if not rows:
            return ExtractOutcome.not_found("CSV had no data rows")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=rows[0],
            as_of_date=datetime.now(UTC).date(),
            raw=rows,
        )


# --- parser factory --------------------------------------------------------
#
# The registry names a parser per source (``parser: edgar_companyfacts``). The
# factory in ``app.data.extractors`` maps that name onto a concrete class, so a
# new vendor only needs a new class plus one YAML line.

ParserFn = Callable[[SourceSpec, str, Any], ExtractOutcome]


def build_url(source: SourceSpec, key: str, **extra: str) -> str:
    """Render an endpoint template.

    ``key`` may be a plain value (``"AAPL"``) or a parameter string
    (``"cik=0000320193;concept=Revenues"``).
    """

    params = HttpExtractor._key_params(key)
    params.update(extra)
    if not params:
        params = {"key": key}
    return source.endpoint.format(key=key, **params)


class OfflineExtractor:
    """Extractor backed by a local fixture — used by tests and by the demo seed.

    It keeps the whole cascade path (priority, attempts, provenance, degradation)
    exercised without touching the network.
    """

    name = "offline"

    def __init__(self, fixtures: dict[str, Any] | None = None) -> None:
        self.fixtures = fixtures or {}

    async def extract(self, source: SourceSpec, key: str) -> ExtractOutcome:
        await asyncio.sleep(0)
        if source.id not in self.fixtures:
            return ExtractOutcome.not_found(f"no fixture for {source.id}")
        payload = self.fixtures[source.id]
        if isinstance(payload, ExtractOutcome):
            return payload
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=payload,
            as_of_date=datetime.now(UTC).date(),
            raw=payload,
        )
