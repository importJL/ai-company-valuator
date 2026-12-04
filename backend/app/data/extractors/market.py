"""Market-data extractors — quotes, beta inputs, peer multiples.

Licence note: the free quote sources used here are **not** redistributable.
They are flagged ``redistribute: false`` in the registry, so the export writers
drop any derived figure that depends on them (PRD NFR-7).
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime
from typing import Any

from app.data.extractor import ExtractOutcome, HttpExtractor
from app.data.registry import SourceSpec
from app.schemas.provenance import SourceAttemptStatus


class YahooChartExtractor(HttpExtractor):
    """Chart endpoint — price, market cap context and history for beta estimation.

    Yahoo runs two front ends (``query1`` / ``query2``). Transport failures can
    fail over, while 429 responses are returned for backoff instead of retried
    immediately against another host.
    """

    name = "yahoo_chart"

    ALTERNATE_HOSTS = ("query2.finance.yahoo.com",)

    async def extract(self, source: SourceSpec, key: str) -> ExtractOutcome:
        """Try the primary host, then the alternates.

        Transport errors can fail over to another host. A 429 is returned for
        backoff rather than immediately sent to another host.
        """

        outcome = await super().extract(source, key)
        if outcome.status is SourceAttemptStatus.RATE_LIMITED:
            return outcome
        if outcome.status is not SourceAttemptStatus.ERROR:
            return outcome

        original = source.endpoint
        for host in self.ALTERNATE_HOSTS:
            # Replace the host only — a naive ``replace("query1", host)`` would
            # duplicate the domain suffix.
            endpoint = re.sub(r"//query1\.finance\.yahoo\.com", f"//{host}", original)
            alternate = source.model_copy(update={"endpoint": endpoint})
            retry = await super().extract(alternate, key)
            if retry.status is not SourceAttemptStatus.ERROR:
                return retry
        return outcome

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid Yahoo JSON: {exc}")
        chart = (payload.get("chart") or {}).get("result")
        if not chart:
            error = (payload.get("chart") or {}).get("error")
            return ExtractOutcome.not_found(f"Yahoo returned no chart data: {error}")
        meta = chart[0].get("meta") or {}
        price = meta.get("regularMarketPrice")
        if price is None:
            return ExtractOutcome.not_found("Yahoo chart has no regular market price")
        timestamps = chart[0].get("timestamp") or []
        closes = ((chart[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        history = [
            {"date": datetime.fromtimestamp(t, tz=UTC).date().isoformat(), "close": c}
            for t, c in zip(timestamps, closes, strict=False)
            if c is not None
        ]
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "symbol": meta.get("symbol", key),
                "price": float(price),
                "currency": meta.get("currency"),
                "exchange": meta.get("exchangeName"),
                "as_of": meta.get("regularMarketTime"),
                "history": history[-1000:],
            },
            as_of_date=datetime.now(UTC).date(),
            unit="price",
            raw=payload,
        )


class StooqQuoteExtractor(HttpExtractor):
    """Keyless fallback quote source."""

    name = "stooq_quote"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            decoded = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            return ExtractOutcome.malformed(f"invalid utf-8: {exc}")
        reader = csv.reader(io.StringIO(decoded))
        rows = [r for r in reader if r]
        if len(rows) < 2:
            return ExtractOutcome.not_found("Stooq returned no quote rows")
        header, values = rows[0], rows[1]
        record = dict(zip(header, values, strict=False))
        close = record.get("Close")
        if not close:
            return ExtractOutcome.not_found("Stooq quote has no close")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"symbol": record.get("Symbol", key), "price": float(close), "record": record},
            as_of_date=datetime.now(UTC).date(),
            unit="price",
            raw=rows,
        )


class CoinGeckoExtractor(HttpExtractor):
    """Digital-asset market data for the digital valuation family."""

    name = "coingecko_coin"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid CoinGecko JSON: {exc}")
        market = payload.get("market_data") or {}
        price = (market.get("current_price") or {}).get("usd")
        if price is None:
            return ExtractOutcome.not_found("CoinGecko payload has no USD price")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "id": payload.get("id", key),
                "symbol": (payload.get("symbol") or "").upper(),
                "name": payload.get("name"),
                "price_usd": float(price),
                "market_cap_usd": float((market.get("market_cap") or {}).get("usd") or 0.0),
                "total_volume_usd": float((market.get("total_volume") or {}).get("usd") or 0.0),
                "circulating_supply": float(market.get("circulating_supply") or 0.0),
                "max_supply": float(market.get("max_supply") or 0.0),
                "ath_usd": float((market.get("ath") or {}).get("usd") or 0.0),
                "ath_change_pct": float(
                    (market.get("ath_change_percentage") or {}).get("usd") or 0.0
                ),
            },
            as_of_date=datetime.now(UTC).date(),
            unit="usd",
            raw=payload,
        )


class DefiLlamaExtractor(HttpExtractor):
    """Protocol TVL / fees for DeFi-linked valuations."""

    name = "defillama_protocol"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid DefiLlama JSON: {exc}")
        tvl = payload.get("tvl")
        if not tvl:
            return ExtractOutcome.not_found("DefiLlama payload has no TVL")
        latest = tvl[-1] if isinstance(tvl, list) and tvl else {}
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "name": payload.get("name"),
                "slug": payload.get("slug", key),
                "tvl_usd": float(latest.get("totalLiquidityUSD") or 0.0),
                "date": latest.get("date"),
                "chain": payload.get("chain"),
                "category": payload.get("category"),
            },
            as_of_date=datetime.now(UTC).date(),
            unit="usd",
            raw=payload,
        )


class DefiLlamaTvlExtractor(HttpExtractor):
    """Current TVL for a protocol — the light endpoint (a few bytes).

    ``/protocol/{slug}`` returns tens of megabytes of metadata; the hot path only
    needs the TVL figure, so the registry points at ``/tvl/{slug}``.
    """

    name = "defillama_tvl"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid DefiLlama JSON: {exc}")
        if isinstance(payload, (int, float)):
            return ExtractOutcome(
                status=SourceAttemptStatus.SUCCESS,
                value={"slug": key, "tvl_usd": float(payload)},
                as_of_date=datetime.now(UTC).date(),
                unit="usd",
                raw=payload,
            )
        tvl = payload.get("tvl")
        if tvl is None:
            return ExtractOutcome.not_found("DefiLlama payload has no TVL")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"slug": payload.get("slug", key), "tvl_usd": float(tvl)},
            as_of_date=datetime.now(UTC).date(),
            unit="usd",
            raw=payload,
        )


def rolling_beta(prices: list[float], benchmark: list[float], periods: int = 252) -> float | None:
    """OLS beta of the asset against the benchmark (fallback when no vendor beta)."""

    if len(prices) != len(benchmark) or len(prices) < periods:
        return None
    rp = _returns(prices)[-periods:]
    rb = _returns(benchmark)[-periods:]
    mean_p = sum(rp) / len(rp)
    mean_b = sum(rb) / len(rb)
    cov = sum((p - mean_p) * (b - mean_b) for p, b in zip(rp, rb, strict=False)) / (len(rp) - 1)
    var_b = sum((b - mean_b) ** 2 for b in rb) / (len(rb) - 1)
    if var_b == 0:
        return None
    return cov / var_b


def _returns(prices: list[float]) -> list[float]:
    return [
        (prices[i] - prices[i - 1]) / prices[i - 1] for i in range(1, len(prices)) if prices[i - 1]
    ]


def payload_facts(payload: Any) -> dict[str, Any]:
    """Normalise heterogeneous extractor payloads to a flat dict."""

    if isinstance(payload, dict):
        return payload
    return {"value": payload}
