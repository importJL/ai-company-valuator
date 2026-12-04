"""Valuation-reference extractors — Damodaran datasets and Fama–French factors.

These are **cold-tier** sources: static workbooks downloaded on a schedule and
versioned by content hash (PRD FR-1.3).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.data.extractor import ExtractOutcome, HttpExtractor
from app.data.registry import SourceSpec
from app.schemas.provenance import SourceAttemptStatus


class _StaticWorkbookExtractor(HttpExtractor):
    """Base class for XLS/XLSX payloads; parsing is delegated to the subclass."""

    name = "static_workbook"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        if not body:
            return ExtractOutcome.not_found("empty workbook payload")
        try:
            rows = self.read_rows(body)
        except Exception as exc:  # noqa: BLE001 - any parse failure is "malformed"
            return ExtractOutcome.malformed(f"could not read workbook: {exc}")
        if not rows:
            return ExtractOutcome.not_found("workbook contained no rows")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value=self.shape(rows),
            as_of_date=datetime.now(UTC).date(),
            unit="rows",
            raw=rows,
        )

    @staticmethod
    def read_rows(body: bytes) -> list[list[Any]]:  # pragma: no cover - needs openpyxl
        import io

        import openpyxl  # type: ignore[import-untyped]

        workbook = openpyxl.load_workbook(io.BytesIO(body), read_only=True, data_only=True)
        sheet = workbook[workbook.sheetnames[0]]
        return [list(row) for row in sheet.iter_rows(values_only=True)]

    def shape(self, rows: list[list[Any]]) -> Any:  # pragma: no cover - overridden
        return rows


class DamodaranErpExtractor(_StaticWorkbookExtractor):
    """Historical implied equity risk premium by year."""

    name = "damodaran_erp"

    def shape(self, rows: list[list[Any]]) -> Any:
        erp_by_year: dict[str, float] = {}
        for row in rows:
            if len(row) >= 2 and isinstance(row[0], (int, float)):
                year = int(row[0])
                try:
                    erp_by_year[str(year)] = float(row[-1])
                except (TypeError, ValueError):
                    continue
        return {"erp_by_year": erp_by_year}


class DamodaranBetaExtractor(_StaticWorkbookExtractor):
    """Industry betas (bottom-up and regression)."""

    name = "damodaran_betas"

    def shape(self, rows: list[list[Any]]) -> Any:
        return {"rows": rows}


class DamodaranCountryRiskExtractor(_StaticWorkbookExtractor):
    """Country risk premiums (rating-based ERP add-on)."""

    name = "damodaran_country_risk"

    def shape(self, rows: list[list[Any]]) -> Any:
        return {"rows": rows}


class DamodaranMultiplesExtractor(_StaticWorkbookExtractor):
    """Industry EV/EBITDA and related multiples (cold tier, non-redistributable)."""

    name = "damodaran_multiples"

    def shape(self, rows: list[list[Any]]) -> Any:
        return {"rows": rows}


class EpaGhgrpExtractor(HttpExtractor):
    """EPA Greenhouse Gas Reporting Program — facility-level emissions (ESG proxy).

    The archive holds one workbook per reporting year; each workbook has a sheet
    per emission source type. Every data sheet starts with three documentation
    rows and then a header row beginning with ``Facility Id``.
    """

    name = "epa_ghgrp"

    MAX_ROWS_PER_SHEET = 400

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        import io
        import zipfile

        try:
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                members = sorted(
                    (name for name in archive.namelist() if name.endswith(".xlsx")),
                    key=_year_of,
                )
                if not members:
                    return ExtractOutcome.not_found("GHGRP archive held no workbooks")
                member = members[-1]
                with archive.open(member) as handle:
                    payload = handle.read()
        except zipfile.BadZipFile as exc:
            return ExtractOutcome.malformed(f"invalid GHGRP archive: {exc}")

        try:
            import openpyxl

            workbook = openpyxl.load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001
            return ExtractOutcome.malformed(f"could not read GHGRP workbook: {exc}")

        sheets: list[dict[str, Any]] = []
        for sheet_name in workbook.sheetnames:
            if sheet_name.lower().startswith("faq"):
                continue
            sheet = workbook[sheet_name]
            rows = [list(row) for row in sheet.iter_rows(values_only=True)]
            header_index = next(
                (
                    index
                    for index, row in enumerate(rows)
                    if row and str(row[0]).strip().lower() == "facility id"
                ),
                None,
            )
            if header_index is None:
                continue
            header = [str(cell).strip() if cell is not None else "" for cell in rows[header_index]]
            data_rows = [
                [str(cell).strip() if cell is not None else "" for cell in row]
                for row in rows[header_index + 1 :][: self.MAX_ROWS_PER_SHEET]
            ]
            sheets.append(
                {
                    "sheet": sheet_name,
                    "header": header,
                    "rows": data_rows,
                    "total_rows": len(rows) - header_index - 1,
                }
            )
        workbook.close()

        if not sheets:
            return ExtractOutcome.not_found("GHGRP workbook held no data sheets")

        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"year": _year_of(member), "workbook": member, "sheets": sheets},
            as_of_date=datetime.now(UTC).date(),
            unit="rows",
            raw={"sheets": len(sheets)},
        )


def _year_of(name: str) -> int:
    """Extract the reporting year from a file name such as ``ghgp_data_2023.xlsx``."""

    import re

    match = re.search(r"(19|20)\d{2}", name)
    return int(match.group(0)) if match else 0


class FamaFrenchExtractor(HttpExtractor):
    """Ken French daily factor series (zip of CSV)."""

    name = "fama_french"

    def parse(self, source: SourceSpec, key: str, body: bytes, text: str | None) -> ExtractOutcome:
        import io
        import zipfile

        try:
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                names = archive.namelist()
                if not names:
                    return ExtractOutcome.not_found("FF archive was empty")
                with archive.open(names[0]) as handle:
                    decoded = handle.read().decode("latin-1")
        except (zipfile.BadZipFile, UnicodeDecodeError) as exc:
            return ExtractOutcome.malformed(f"invalid Fama-French archive: {exc}")
        lines = [line for line in decoded.splitlines() if line.strip()]
        if len(lines) < 3:
            return ExtractOutcome.not_found("FF archive had too few rows")
        return ExtractOutcome(
            status=SourceAttemptStatus.SUCCESS,
            value={"rows": lines[-260:], "header": lines[0]},
            as_of_date=datetime.now(UTC).date(),
            unit="rows",
            raw=lines,
        )
