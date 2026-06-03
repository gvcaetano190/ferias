from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl


class SpreadsheetParser:
    MAX_EXPECTED_VACATION_DAYS = 62

    def __init__(self, *, allowed_systems: list[str]) -> None:
        self.allowed_systems = allowed_systems

    def process_workbook(self, spreadsheet: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        workbook = openpyxl.load_workbook(spreadsheet, data_only=True)
        records: list[dict[str, Any]] = []
        processed_sheets: list[dict[str, Any]] = []

        for sheet_name in workbook.sheetnames:
            month, year = self.extract_month_year(sheet_name)
            rows = self.process_sheet(workbook[sheet_name], sheet_name, month, year)
            records.extend(rows)
            processed_sheets.append(
                {
                    "nome": sheet_name,
                    "mes": month,
                    "ano": year,
                    "total_funcionarios": len(rows),
                }
            )

        return records, processed_sheets

    def process_sheet(self, worksheet, sheet_name: str, month: int, year: int) -> list[dict[str, Any]]:
        raw_rows = [[cell.value for cell in row] for row in worksheet.iter_rows()]
        return self.process_sheet_rows(raw_rows, sheet_name, month, year)

    def process_sheet_rows(
        self,
        raw_rows: list[list[Any]],
        sheet_name: str,
        month: int,
        year: int,
    ) -> list[dict[str, Any]]:
        if not raw_rows:
            return []

        header_indexes: dict[int, str] = {}
        header_lookup: dict[str, int] = {}
        for index, cell_value in enumerate(raw_rows[0], start=0):
            if cell_value is None:
                continue
            column_name = str(cell_value).strip()
            header_indexes[index] = column_name
            header_lookup[column_name.upper()] = index

        indexes = {
            "unidade": self.first_match(header_lookup, ["RESP.", "RESP", "UNIDADE", "RESPONSAVEL", "RESPONSÁVEL"], 0),
            "nome": self.first_match(header_lookup, ["NOME", "FUNCIONÁRIO", "FUNCIONARIO", "COLABORADOR"], 1),
            "email": self.first_match(header_lookup, ["EMAIL", "E-MAIL", "MAIL"]),
            "login_totvs": self.first_match(header_lookup, ["LOGIN TOTVS", "TOTVS LOGIN", "USUARIO TOTVS", "USUARIO RM"]),
            "motivo": self.first_match(header_lookup, ["MOTIVO", "TIPO", "RAZÃO", "RAZAO"], 2),
            "saida": self.first_match(header_lookup, ["SAÍDA", "SAIDA", "DATA SAÍDA", "DATA SAIDA", "INÍCIO", "INICIO"], 3),
            "retorno": self.first_match(
                header_lookup,
                [
                    "RETORNO",
                    "RETORNO/LIBERAÇÃO",
                    "RETORNO/LIBERACAO",
                    "LIBERAÇÃO",
                    "LIBERACAO",
                    "DATA RETORNO",
                    "FIM",
                    "E",
                ],
                6,
            ),
            "gestor": next((idx for name, idx in header_lookup.items() if "GESTOR" in name), None),
        }

        system_indexes: dict[str, int] = {}
        for idx, column_name in header_indexes.items():
            name_upper = column_name.upper()
            for system_name in self.allowed_systems:
                if system_name.upper() in name_upper:
                    system_indexes[system_name] = idx
                    break

        rows: list[dict[str, Any]] = []
        for row in raw_rows[1:]:
            raw_name = self.value_from_row(row, indexes["nome"])
            if self.is_blank(raw_name):
                continue

            raw_email = self.value_from_row(row, indexes["email"])
            raw_login_totvs = self.value_from_row(row, indexes["login_totvs"])
            raw_start = self.value_from_row(row, indexes["saida"])
            raw_end = self.value_from_row(row, indexes["retorno"])
            start_date = self.normalize_date(self.parse_date(raw_start), month, year)
            end_date = self.normalize_return_date(self.parse_date(raw_end), start_date)
            if not start_date or not end_date:
                continue

            email = self.normalize_email(raw_email)
            row_data = {
                "nome": str(raw_name).strip(),
                "email": email,
                "login_ad": self.extract_login(email),
                "login_totvs": self.clean_text(raw_login_totvs) or self.extract_login(email),
                "unidade": self.clean_text(self.value_from_row(row, indexes["unidade"])),
                "motivo": self.clean_text(self.value_from_row(row, indexes["motivo"])),
                "data_saida": start_date.strftime("%Y-%m-%d"),
                "data_retorno": end_date.strftime("%Y-%m-%d"),
                "gestor": self.clean_text(self.value_from_row(row, indexes["gestor"])),
                "aba_origem": sheet_name,
                "mes": month,
                "ano": year,
                "acessos": {},
            }

            for system_name in self.allowed_systems:
                status = self.map_access_status(self.value_from_row(row, system_indexes.get(system_name)))
                row_data["acessos"][system_name] = status
            rows.append(row_data)

        return rows

    def calculate_file_hash(self, path: Path) -> str:
        with path.open("rb") as file_handle:
            return hashlib.md5(file_handle.read()).hexdigest()

    def extract_month_year(self, sheet_name: str) -> tuple[int, int]:
        months = {
            "JANEIRO": 1,
            "FEVEREIRO": 2,
            "MARÇO": 3,
            "MARCO": 3,
            "ABRIL": 4,
            "MAIO": 5,
            "JUNHO": 6,
            "JULHO": 7,
            "AGOSTO": 8,
            "SETEMBRO": 9,
            "OUTUBRO": 10,
            "NOVEMBRO": 11,
            "DEZEMBRO": 12,
        }
        upper_name = sheet_name.upper()
        month = next((value for key, value in months.items() if key in upper_name), datetime.now().month)

        four_digits = re.search(r"(20\d{2})", sheet_name)
        if four_digits:
            return month, int(four_digits.group(1))

        two_digits = re.search(r"(\d{2})$", sheet_name)
        if two_digits:
            year = int(two_digits.group(1))
            return month, 2000 + year if year <= 30 else 1900 + year

        return month, datetime.now().year

    def first_match(self, lookup: dict[str, int], candidates: list[str], fallback: int | None = None) -> int | None:
        for candidate in candidates:
            if candidate in lookup:
                return lookup[candidate]
        return fallback

    def value_from_row(self, row, index: int | None):
        if index is None or index >= len(row):
            return None
        cell = row[index]
        return getattr(cell, "value", cell)

    def clean_text(self, value: Any) -> str:
        if self.is_blank(value):
            return ""
        return str(value).strip()

    def is_blank(self, value: Any) -> bool:
        if value is None:
            return True
        string_value = str(value).strip().lower()
        return string_value in {"", "nan", "none"}

    def parse_date(self, value: Any) -> date | None:
        if self.is_blank(value):
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        for fmt in (
            "%d/%m/%Y",
            "%m/%d/%Y",
            "%d/%m/%y",
            "%m/%d/%y",
            "%Y-%m-%d",
            "%d-%m-%Y",
            "%m-%d-%Y",
            "%d-%m-%y",
            "%m-%d-%y",
            "%d/%m",
            "%m/%d",
            "%d-%m",
            "%m-%d",
        ):
            try:
                return datetime.strptime(str(value).split()[0], fmt).date()
            except ValueError:
                continue
        return None

    def normalize_date(self, value: date | None, month: int, year: int) -> date | None:
        if value is None:
            return value

        normalized = value
        if normalized.day <= 12 and normalized.month != month:
            try:
                inverted = date(year, normalized.day, normalized.month)
            except ValueError:
                inverted = normalized
            if inverted.month == month:
                normalized = inverted

        if normalized.month == month and normalized.year != year:
            try:
                normalized = normalized.replace(year=year)
            except ValueError:
                return normalized

        return normalized

    def normalize_return_date(self, return_date: date | None, start_date: date | None) -> date | None:
        if return_date is None or start_date is None:
            return return_date

        normalized = return_date
        inverted = None
        if normalized.day <= 12:
            try:
                inverted = date(normalized.year, normalized.day, normalized.month)
            except ValueError:
                inverted = None

        if inverted and normalized.month != start_date.month:
            if inverted.month == start_date.month and inverted >= start_date:
                normalized = inverted

        if normalized < start_date and normalized.day <= 12:
            try:
                inverted = date(normalized.year, normalized.day, normalized.month)
            except ValueError:
                inverted = normalized
            if inverted >= start_date:
                normalized = inverted

        if normalized.year != start_date.year:
            try:
                same_year = normalized.replace(year=start_date.year)
            except ValueError:
                same_year = normalized
            if same_year >= start_date:
                normalized = same_year
            else:
                try:
                    next_year = normalized.replace(year=start_date.year + 1)
                except ValueError:
                    next_year = normalized
                if next_year >= start_date:
                    normalized = next_year

        if inverted and inverted >= start_date:
            current_duration = (normalized - start_date).days
            inverted_duration = (inverted - start_date).days
            if current_duration > self.MAX_EXPECTED_VACATION_DAYS and 0 <= inverted_duration <= self.MAX_EXPECTED_VACATION_DAYS:
                normalized = inverted

        return normalized

    def normalize_email(self, value: Any) -> str:
        if self.is_blank(value):
            return ""
        email = str(value).strip().lower()
        return "" if email in {"#n/d", "#n/a", "np", "n/a"} else email

    def extract_login(self, email: str) -> str:
        if not email:
            return ""
        suffix = "@printi.com.br"
        if email.endswith(suffix):
            return email[:-len(suffix)]
        return email.split("@")[0]

    def map_access_status(self, value: Any) -> str:
        if str(value or "").strip() == "-":
            return "NP"
        if self.is_blank(value):
            return "NB"
        normalized = str(value).strip().upper()
        if normalized in {"BLOQUEADO", "BLOQ"}:
            return "BLOQUEADO"
        if normalized in {"LIBERADO", "LIB"}:
            return "LIBERADO"
        if normalized in {"-", "NP", "N/P", "N\\A", "NA", "N/A"}:
            return "NP"
        return "NB"
