"""Macro / rates extractors — FRED, US Treasury par yield curve, World Bank."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, date, datetime

from app.data.extractor import ExtractOutcome, HttpExtractor
from app.data.registry import SourceSpec
from app.schemas.provenance import SourceAttemptStatus


class FredSeriesExtractor(HttpExtractor):
    """FRED observations (JSON API or the keyless CSV fallback)."""

    name = "fred_series"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid FRED JSON: {exc}")
        observations = payload.get("observations") or []
        if not observations:
            return ExtractOutcome.not_found("FRED returned no observations")
        usable = [o for o in observations if o.get("value") not in (None, ".")]
        if not usable:
            return ExtractOutcome.not_found("FRED observations contain no numeric values")
        latest = usable[-1]
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "series_id": payload.get("series_id") or latest.get("series_id"),
                "value": float(latest["value"]),
                "date": latest.get("date"),
                "unit": "observation",
                "history": [
                    {"date": o.get("date"), "value": float(o["value"])} for o in usable[-500:]
                ],
            },
            as_of_date=_iso_date(latest.get("date")),
            unit="observation",
            raw=payload,
        )


class FredCsvExtractor(HttpExtractor):
    """Keyless FRED CSV fallback (``fredgraph.csv?id=<series>``)."""

    name = "fred_csv"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        rows = _read_csv(body)
        if len(rows) < 2:
            return ExtractOutcome.not_found("FRED CSV had no data rows")
        header, *data = rows
        usable = [r for r in data if len(r) >= 2 and r[1] not in ("", ".")]
        if not usable:
            return ExtractOutcome.not_found("FRED CSV had no numeric values")
        series_id = header[0] if header else key
        latest = usable[-1]
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "series_id": series_id,
                "value": float(latest[1]),
                "date": latest[0],
                "history": [{"date": r[0], "value": float(r[1])} for r in usable[-500:]],
            },
            as_of_date=_iso_date(latest[0]),
            unit="observation",
            raw=rows,
        )


class TreasuryYieldCurveExtractor(HttpExtractor):
    """US Treasury par yield curve (daily CSV, no API key)."""

    name = "treasury_yield_curve"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        rows = _read_csv(body)
        if len(rows) < 2:
            return ExtractOutcome.not_found("Treasury CSV had no data rows")
        header, *data = rows
        if not data:
            return ExtractOutcome.not_found("Treasury CSV had no rows")
        latest = data[0]
        curve: dict[str, float] = {}
        for name, value in zip(header[1:], latest[1:], strict=False):
            try:
                curve[name.strip()] = float(value)
            except (TypeError, ValueError):
                continue
        if not curve:
            return ExtractOutcome.malformed("Treasury CSV had no numeric curve points")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"date": latest[0].strip(), "curve": curve},
            as_of_date=_iso_date(latest[0].strip()),
            unit="percent",
            raw=rows,
        )


class TreasuryYieldCurveJsonExtractor(HttpExtractor):
    """Live US Treasury JSON endpoint.

    The legacy ``daily-treasury-rates.csv`` path now returns HTTP 404 — the
    Treasury rebuilt its site. ``/api/rates/daily_treasury_yield_curve/current.json``
    is the live endpoint and ships a companion ``manifest.json`` whose per-file
    ``sha256`` is used directly as the FR-1.5 version hash.
    """

    name = "treasury_yield_curve_json"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid Treasury JSON: {exc}")

        # The live endpoint publishes the curve under "current"; the older
        # "data"-shaped payload is still accepted.
        current = payload.get("current")
        curve: dict[str, float] = {}
        curve_date = payload.get("effective_date")
        if isinstance(current, dict):
            for label, value in current.items():
                if label.lower() == "date":
                    curve_date = value
                    continue
                try:
                    curve[str(label)] = float(value)
                except (TypeError, ValueError):
                    continue
        else:
            data = payload.get("data")
            if not isinstance(data, list) or not data:
                return ExtractOutcome.not_found("Treasury JSON contained no observations")
            latest = data[0]
            for row in latest:
                if not isinstance(row, dict):
                    continue
                label = row.get("label")
                value = row.get("value")
                if label is None or value is None:
                    continue
                try:
                    curve[str(label)] = float(value)
                except (TypeError, ValueError):
                    continue
            curve_date = latest[0].get("date")

        if not curve:
            return ExtractOutcome.malformed("Treasury JSON had no numeric curve points")

        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "date": curve_date,
                "curve": curve,
                "source": payload.get("source"),
                "rate_type": payload.get("rate_type"),
                "version_hash": payload.get("sha256") or payload.get("version"),
            },
            as_of_date=_iso_date(curve_date),
            unit="percent",
            raw=payload,
        )


class TreasuryXmlCurveExtractor(HttpExtractor):
    """Real-yield and bill-rate curves published as XML."""

    name = "treasury_xml_curve"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            decoded = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            return ExtractOutcome.malformed(f"invalid utf-8: {exc}")

        # The three Treasury XML feeds share a shape: a stream of leaf tags in
        # which one carries the observation date and the rest are numbers. The
        # newest observation is the one we want.
        tokens = re.findall(r"<([A-Za-z0-9_\-]+)>([^<]*)</\1>", decoded)
        current_date: date | None = None
        latest_date: date | None = None
        latest_curve: dict[str, float] = {}
        curve: dict[str, float] = {}
        for tag, raw_value in tokens:
            value = raw_value.strip()
            if not value:
                continue
            if "DATE" in tag.upper():
                parsed = _parse_treasury_date(value)
                if parsed is not None:
                    if current_date is not None and current_date != parsed:
                        curve = {}
                    current_date = parsed
                    if latest_date is None or parsed >= latest_date:
                        latest_date = parsed
                        latest_curve = dict(curve)
                    continue
            try:
                numeric = float(value)
            except ValueError:
                continue
            curve[_treasury_series_id(tag)] = numeric
            if latest_date is not None and current_date == latest_date:
                latest_curve[_treasury_series_id(tag)] = numeric

        if not latest_curve:
            latest_curve = curve
        if not latest_curve:
            return ExtractOutcome.not_found("Treasury XML had no curve rows")

        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "date": latest_date.isoformat() if latest_date else None,
                "curve": latest_curve,
            },
            as_of_date=latest_date,
            unit="percent",
            raw=decoded[:20_000],
        )


class FrankfurterFxExtractor(HttpExtractor):
    """Blended FX rates — free for commercial use including in exports."""

    name = "frankfurter_fx"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid Frankfurter JSON: {exc}")
        # /v2/rates returns a list of {date, base, quote, rate} rows;
        # /v1/rates returns {"base": …, "rates": {…}}.
        if isinstance(payload, list):
            rates: dict[str, float] = {}
            base = None
            date_value = None
            for row in payload:
                if not isinstance(row, dict):
                    continue
                base = base or row.get("base")
                date_value = date_value or row.get("date")
                quote = row.get("quote")
                rate = row.get("rate")
                if quote is None or rate is None:
                    continue
                rates[str(quote)] = float(rate)
            if not rates:
                return ExtractOutcome.not_found("Frankfurter returned no rates")
            return ExtractOutcome(
                status=SourceAttemptStatus.SUCCESS,
                value={"base": base or "EUR", "date": date_value, "rates": rates},
                as_of_date=_iso_date(date_value),
                unit="rate",
                raw=payload,
            )

        rates = payload.get("rates")
        if not isinstance(rates, dict) or not rates:
            return ExtractOutcome.not_found("Frankfurter returned no rates")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "base": payload.get("base", "EUR"),
                "date": payload.get("date"),
                "rates": {str(k): float(v) for k, v in rates.items()},
            },
            as_of_date=_iso_date(payload.get("date")),
            unit="rate",
            raw=payload,
        )


class WorldBankIndicatorExtractor(HttpExtractor):
    """World Bank indicator series (GDP, inflation, ...)."""

    name = "worldbank_indicator"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid World Bank JSON: {exc}")
        if not isinstance(payload, list) or len(payload) < 2:
            return ExtractOutcome.not_found("World Bank returned an empty payload")
        records = payload[1] or []
        usable = [r for r in records if r.get("value") is not None]
        if not usable:
            return ExtractOutcome.not_found("World Bank returned no values")
        latest = usable[-1]
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={
                "indicator": latest.get("indicator", {}).get("id"),
                "country": latest.get("countryiso3code"),
                "value": float(latest["value"]),
                "date": latest.get("date"),
                "history": [
                    {
                        "country": r.get("countryiso3code"),
                        "date": r.get("date"),
                        "value": r.get("value"),
                    }
                    for r in usable[-2000:]
                ],
            },
            as_of_date=datetime.now(UTC).date(),
            unit="indicator",
            raw=payload,
        )


def _read_csv(body: bytes) -> list[list[str]]:
    try:
        decoded = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"invalid utf-8: {exc}") from exc
    return [row for row in csv.reader(io.StringIO(decoded)) if row]


_MONTHS = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}


def _parse_treasury_date(value: str) -> date | None:
    """Parse the Treasury XML date formats (``01-DEC-26``, ``12/02/2026``)."""

    text = value.strip().upper()
    try:
        day, month_name, year = text.split("-")
        month = _MONTHS.get(month_name)
        if month is None:
            return None
        full_year = 2000 + int(year) if int(year) < 100 else int(year)
        return date(full_year, month, int(day))
    except (ValueError, TypeError):
        pass
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _treasury_series_id(tag: str) -> str:
    """Map an XML tag onto a stable series id (``BC_10YEAR`` → ``ust_10y``)."""

    name = tag.upper()
    for prefix in ("ROUND_B1_", "BC_", "TC_", "TIPS_"):
        if name.startswith(prefix):
            name = name[len(prefix) :]
    name = name.replace("_YEAR", "Y").replace("_MONTH", "M").replace("_WEEK", "W")
    name = name.replace("_", "")
    if name.endswith("2"):
        name = name[:-1]
    return f"ust_{name.lower()}"


def _iso_date(value: str | None) -> date:
    if not value:
        return datetime.now(UTC).date()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return datetime.now(UTC).date()
