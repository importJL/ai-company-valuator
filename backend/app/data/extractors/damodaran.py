"""Damodaran reference datasets — ERP, industry betas, country risk, multiples.

These are the **cold-tier** valuation-reference sources (PRD FR-1.3). The
licence position is delicate: Damodaran publishes the tables with *"no strings
attached"*, but they are compiled from Bloomberg / Capital IQ / Compustat. The
registry therefore marks them ``redistribute: false`` and they are used as
*assumptions* (sector default WACC, ERP vintage) rather than as exportable
source values.

Two structural facts drive the parsing:

* every workbook opens with a **"Variables & FAQ"** sheet — the data lives on a
  second sheet (``Industry Averages``, ``ERPs by country``,
  ``Historical Impl Premiums``);
* the data sheet starts with a few metadata rows, then a **header row** whose
  first cell is the row label (``Industry Name`` / ``Country`` / ``Year``).

File formats differ per dataset: ``histimpl.xls`` and ``betas.xls`` are BIFF
(``.xls``) and need ``xlrd``; ``ctryprem.xlsx`` is OOXML and needs ``openpyxl``.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

from app.data.extractor import ExtractOutcome, HttpExtractor
from app.data.registry import SourceSpec
from app.schemas.provenance import SourceAttemptStatus


def read_workbook_sheets(body: bytes) -> dict[str, list[list[Any]]]:
    """Read every sheet of a BIFF (.xls) or OOXML (.xlsx) workbook."""

    sheets: dict[str, list[list[Any]]] = {}
    if body[:2] == b"PK":  # OOXML container
        import openpyxl

        workbook = openpyxl.load_workbook(io.BytesIO(body), read_only=True, data_only=True)
        for name in workbook.sheetnames:
            sheet = workbook[name]
            sheets[name] = [list(row) for row in sheet.iter_rows(values_only=True)]
        workbook.close()
        return sheets

    import xlrd

    workbook = xlrd.open_workbook(file_contents=body)
    for name in workbook.sheet_names():
        sheet = workbook.sheet_by_name(name)
        sheets[name] = [sheet.row_values(index) for index in range(sheet.nrows)]
    return sheets


def read_workbook(body: bytes) -> list[list[Any]]:
    """The first sheet of a workbook (kept for compatibility)."""

    sheets = read_workbook_sheets(body)
    if not sheets:
        return []
    return next(iter(sheets.values()))


def pick_sheet(
    sheets: dict[str, list[list[Any]]], preferred: tuple[str, ...]
) -> tuple[str, list[list[Any]]]:
    """Choose the data sheet: the first preferred name, else the largest sheet."""

    for name in preferred:
        if name in sheets:
            return name, sheets[name]
    best_name, best_rows = "", []
    for name, rows in sheets.items():
        if len(rows) > len(best_rows):
            best_name, best_rows = name, rows
    return best_name, best_rows


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        text = value.strip()
        return text or None
    return value


def _to_float(value: Any) -> float | None:
    value = _clean(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.replace(",", "").replace("%", "").strip()
        if text in ("", "N/A", "NA", "#N/A", "-"):
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _header_row(rows: list[list[Any]], markers: tuple[str, ...]) -> int | None:
    """Index of the header row — the first row whose first cell matches a marker."""

    for index, row in enumerate(rows):
        first = _clean(row[0] if row else None)
        if isinstance(first, str) and first.strip().lower() in markers:
            return index
    return None


def _column_values(row: list[Any], header: list[str]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for index, column in enumerate(header):
        if not column or index == 0 or index >= len(row):
            continue
        values[column] = _to_float(row[index])
    return values


class DamodaranExtractorBase(HttpExtractor):
    """Shared workbook plumbing."""

    name = "damodaran"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        try:
            sheets = read_workbook_sheets(body)
        except Exception as exc:  # noqa: BLE001 - any parse failure is "malformed"
            return ExtractOutcome.malformed(f"could not read workbook: {exc}")
        if not sheets:
            return ExtractOutcome.not_found("workbook contained no sheets")
        try:
            value = self.shape(sheets)
        except Exception as exc:  # noqa: BLE001
            return ExtractOutcome.malformed(f"could not shape workbook: {exc}")
        if not value or not value.get("count"):
            return ExtractOutcome.not_found("workbook contained no usable rows")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=value,
            as_of_date=datetime.now(UTC).date(),
            unit="rows",
            raw={"sheet": value.get("sheet")},
        )

    def shape(self, sheets: dict[str, list[list[Any]]]) -> Any:  # pragma: no cover - overridden
        return {}


class DamodaranErpExtractor(DamodaranExtractorBase):
    """Implied equity risk premium by year (``histimpl.xls``).

    The sheet is a time series: a header row (``Year``, ``Earnings Yield``,
    ``T.Bill Rate``, ``Implied ERP`` …) followed by one row per year. When the
    workbook does not publish an explicit ERP column it is derived as
    *earnings yield − T-bill rate*, which is Damodaran's own definition.
    """

    name = "damodaran_erp"
    SHEETS = ("Historical Impl Premiums", "Historical Implied Premiums")
    HEADER_MARKERS = ("year",)

    def shape(self, sheets: dict[str, list[list[Any]]]) -> Any:
        sheet_name, rows = pick_sheet(sheets, self.SHEETS)
        header_index = _header_row(rows, self.HEADER_MARKERS)
        if header_index is None:
            return {}
        header = [str(cell).strip() if cell is not None else "" for cell in rows[header_index]]

        columns: dict[str, dict[str, float]] = {}
        for row in rows[header_index + 1 :]:
            year = _to_float(row[0] if row else None)
            if year is None:
                continue
            year_int = int(year)
            if year_int < 1900 or year_int > 2100:
                continue
            values: dict[str, float] = {}
            for index, column in enumerate(header):
                if index == 0 or index >= len(row) or not column:
                    continue
                numeric = _to_float(row[index])
                if numeric is not None:
                    values[column] = numeric
            if values:
                columns[str(year_int)] = values

        # The headline ERP is the FCFE-based figure when the workbook publishes
        # it; otherwise fall back to the earnings yield minus the T-bill rate.
        erp_by_year: dict[str, float] = {}
        for year, values in columns.items():
            premium = None
            for column in ("Implied ERP (FCFE)", "Implied ERP with risk adjustment"):
                if column in values:
                    premium = values[column]
                    break
            if premium is None:
                earnings = values.get("Earnings Yield")
                bill = values.get("T.Bill Rate")
                if earnings is not None and bill is not None:
                    premium = earnings - bill
            if premium is not None:
                erp_by_year[year] = premium

        latest = max(erp_by_year) if erp_by_year else None
        return {
            "dataset": "equity_risk_premium",
            "sheet": sheet_name,
            "header": header,
            "erp_by_year": erp_by_year,
            "columns": columns,
            "latest_year": latest,
            "latest_erp": erp_by_year.get(latest) if latest else None,
            "count": len(columns),
        }


class DamodaranBetaExtractor(DamodaranExtractorBase):
    """Industry betas — bottom-up and regression (``betas.xls``)."""

    name = "damodaran_betas"
    SHEETS = ("Industry Averages",)
    HEADER_MARKERS = ("industry name",)

    def shape(self, sheets: dict[str, list[list[Any]]]) -> Any:
        sheet_name, rows = pick_sheet(sheets, self.SHEETS)
        header_index = _header_row(rows, self.HEADER_MARKERS)
        if header_index is None:
            return {}
        header = [str(cell).strip() if cell is not None else "" for cell in rows[header_index]]

        industries: list[dict[str, Any]] = []
        for row in rows[header_index + 1 :]:
            name = _clean(row[0] if row else None)
            if not isinstance(name, str):
                continue
            values = _column_values(row, header)
            if not values:
                continue
            beta = None
            for column, value in values.items():
                if column.lower().strip() == "beta":
                    beta = value
                    break
            industries.append(
                {
                    "region": "US",
                    "industry": name,
                    "beta": beta,
                    "values": values,
                }
            )

        return {
            "dataset": "industry_betas",
            "sheet": sheet_name,
            "header": header,
            "industries": industries,
            "count": len(industries),
        }


class DamodaranCountryRiskExtractor(DamodaranExtractorBase):
    """Country risk premiums (``ctryprem.xlsx``)."""

    name = "damodaran_country_risk"
    SHEETS = ("ERPs by country", "Country Risk Premium")
    HEADER_MARKERS = ("country",)

    def shape(self, sheets: dict[str, list[list[Any]]]) -> Any:
        sheet_name, rows = pick_sheet(sheets, self.SHEETS)
        header_index = _header_row(rows, self.HEADER_MARKERS)
        if header_index is None:
            return {}
        header = [str(cell).strip() if cell is not None else "" for cell in rows[header_index]]

        countries: list[dict[str, Any]] = []
        for row in rows[header_index + 1 :]:
            name = _clean(row[0] if row else None)
            if not isinstance(name, str):
                continue
            values = _column_values(row, header)
            if not values:
                continue
            rating = None
            for cell in row[1:4]:
                if isinstance(cell, str) and cell.strip():
                    rating = cell.strip()
                    break
            countries.append(
                {
                    "country": name,
                    "rating": rating,
                    "country_risk_premium": next(
                        (
                            value
                            for column, value in values.items()
                            if "risk premium" in column.lower() and "country" in column.lower()
                        ),
                        None,
                    ),
                    "values": values,
                }
            )

        return {
            "dataset": "country_risk_premium",
            "sheet": sheet_name,
            "header": header,
            "countries": countries,
            "count": len(countries),
        }


class DamodaranMultiplesExtractor(DamodaranExtractorBase):
    """Industry EV/EBITDA and related multiples (``vebitda.xls``)."""

    name = "damodaran_multiples"
    SHEETS = ("Industry Averages",)
    HEADER_MARKERS = ("industry name",)

    def shape(self, sheets: dict[str, list[list[Any]]]) -> Any:
        sheet_name, rows = pick_sheet(sheets, self.SHEETS)
        header_index = _header_row(rows, self.HEADER_MARKERS)
        if header_index is None:
            return {}
        header = [str(cell).strip() if cell is not None else "" for cell in rows[header_index]]

        industries: list[dict[str, Any]] = []
        for row in rows[header_index + 1 :]:
            name = _clean(row[0] if row else None)
            if not isinstance(name, str):
                continue
            values = _column_values(row, header)
            if not values:
                continue
            ev_ebitda = next(
                (
                    value
                    for column, value in values.items()
                    if column.upper().replace(" ", "") == "EV/EBITDA"
                ),
                None,
            )
            industries.append(
                {
                    "industry": name,
                    "ev_ebitda": ev_ebitda,
                    "values": values,
                }
            )

        return {
            "dataset": "industry_multiples",
            "sheet": sheet_name,
            "header": header,
            "industries": industries,
            "count": len(industries),
        }
