from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import certifi
import requests
from django.conf import settings

from collections.abc import Callable

from apps.shared.services.google_sheets import build_export_url, build_gspread_client, extract_sheet_id
from apps.shared.spreadsheet.parser import SpreadsheetParser
from apps.shared.spreadsheet.types import SpreadsheetSnapshot


class GoogleSheetsApiSource:
    API_BATCH_GET_SIZE = 20

    def __init__(
        self,
        *,
        parser: SpreadsheetParser,
        spreadsheet_url: str,
        client_factory: Callable[[], object | None] = build_gspread_client,
    ) -> None:
        self.parser = parser
        self.spreadsheet_url = spreadsheet_url
        self.client_factory = client_factory

    def read_snapshot(self) -> SpreadsheetSnapshot:
        sheet_id = extract_sheet_id(self.spreadsheet_url)
        if not sheet_id:
            raise ValueError("Google Sheets URL invalida.")

        client = self.client_factory()
        if client is None:
            raise ValueError("Google Sheets API nao configurada.")

        metadata = client.http_client.fetch_sheet_metadata(sheet_id)
        sheets_metadata = metadata.get("sheets", [])
        if not sheets_metadata:
            raise ValueError("Nenhuma aba encontrada na planilha.")

        worksheet_titles = [
            item.get("properties", {}).get("title", "")
            for item in sheets_metadata
            if item.get("properties", {}).get("title")
        ]
        records = []
        processed_sheets = []
        hash_payload = []

        for range_batch in self._chunked([self._worksheet_range(title) for title in worksheet_titles], self.API_BATCH_GET_SIZE):
            batch_payload = client.http_client.values_batch_get(sheet_id, range_batch)
            for value_range in batch_payload.get("valueRanges", []):
                range_name = value_range.get("range", "")
                worksheet_title = self._extract_title_from_range(range_name)
                raw_rows = value_range.get("values", [])
                month, year = self.parser.extract_month_year(worksheet_title)
                rows = self.parser.process_sheet_rows(raw_rows, worksheet_title, month, year)
                records.extend(rows)
                processed_sheets.append(
                    {
                        "nome": worksheet_title,
                        "mes": month,
                        "ano": year,
                        "total_funcionarios": len(rows),
                    }
                )
                hash_payload.append({"sheet": worksheet_title, "rows": raw_rows})

        content_hash = hashlib.md5(
            json.dumps(hash_payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return SpreadsheetSnapshot(
            records=records,
            sheets=processed_sheets,
            content_hash=content_hash,
            source="google_sheets_api",
            file_label="api:google_sheets",
        )

    def _worksheet_range(self, worksheet_title: str) -> str:
        escaped_title = worksheet_title.replace("'", "''")
        return f"'{escaped_title}'"

    def _extract_title_from_range(self, range_name: str) -> str:
        title = (range_name or "").split("!", 1)[0].strip()
        if title.startswith("'") and title.endswith("'"):
            title = title[1:-1].replace("''", "'")
        return title

    def _chunked(self, values: list[str], size: int) -> list[list[str]]:
        return [values[index : index + size] for index in range(0, len(values), size)]


class XlsxExportSource:
    def __init__(self, *, parser: SpreadsheetParser, spreadsheet_url: str, cache_minutes: int) -> None:
        self.parser = parser
        self.spreadsheet_url = spreadsheet_url
        self.cache_minutes = cache_minutes

    def read_snapshot(self, *, force: bool = False) -> SpreadsheetSnapshot:
        spreadsheet = self.download_spreadsheet(force=force)
        records, sheets = self.parser.process_workbook(spreadsheet)
        return SpreadsheetSnapshot(
            records=records,
            sheets=sheets,
            content_hash=self.parser.calculate_file_hash(spreadsheet),
            source="xlsx_export",
            file_label=str(spreadsheet),
        )

    def download_spreadsheet(self, force: bool = False) -> Path:
        cached_files = sorted(
            settings.DOWNLOAD_DIR.glob("planilha_*.xlsx"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        if cached_files and not force:
            latest = cached_files[0]
            age_minutes = (datetime.now().timestamp() - latest.stat().st_mtime) / 60
            if age_minutes <= self.cache_minutes:
                return latest

        sheet_id = extract_sheet_id(self.spreadsheet_url)
        if not sheet_id:
            raise ValueError("Google Sheets URL invalida.")

        download_url = build_export_url(sheet_id, file_format="xlsx")
        target = settings.DOWNLOAD_DIR / f"planilha_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        self.fetch_file(download_url, target)
        return target

    def fetch_file(self, url: str, target: Path) -> None:
        try:
            response = requests.get(url, timeout=60, stream=True, verify=certifi.where())
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ValueError(f"Falha ao baixar planilha do Google Sheets: {exc}") from exc

        with target.open("wb") as file_handle:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    file_handle.write(chunk)
