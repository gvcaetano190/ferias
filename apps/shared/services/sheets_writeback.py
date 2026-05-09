import logging
import re
from datetime import datetime

from django.conf import settings

try:
    import gspread
except ModuleNotFoundError:
    gspread = None

try:
    from google.oauth2.service_account import Credentials
except ModuleNotFoundError:
    Credentials = None

from apps.core.models import OperationalSettings
from apps.shared.services.google_sheets import extract_sheet_id

logger = logging.getLogger(__name__)


class GoogleSheetsWritebackService:
    """
    Servico para atualizar o status operacional (AD, VPN, TOTVS, etc)
    diretamente na planilha do Google Sheets via API (gspread).
    """

    def __init__(self):
        self.operational_settings = OperationalSettings.get_solo()
        self.credentials_path = self._resolve_credentials_path()
        self.client = None
        self._authenticate()

    def _resolve_credentials_path(self):
        configured_path = getattr(settings, "GOOGLE_SERVICE_ACCOUNT_FILE", None)
        if configured_path and configured_path.exists():
            return configured_path
        legacy_path = settings.BASE_DIR / "credenciais.json"
        if legacy_path.exists():
            return legacy_path
        return configured_path or legacy_path

    def _authenticate(self):
        if gspread is None or Credentials is None:
            logger.warning(
                "Dependencias do Google Sheets ausentes (gspread/google-auth). Writeback ignorado."
            )
            return

        if not self.credentials_path.exists():
            logger.warning(
                "Credencial Google Sheets nao encontrada em %s. Writeback ignorado.",
                self.credentials_path,
            )
            return

        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        try:
            creds = Credentials.from_service_account_file(str(self.credentials_path), scopes=scopes)
            self.client = gspread.authorize(creds)
        except Exception as exc:
            logger.exception("Falha ao autenticar no Google Sheets: %s", exc)

    def is_configured(self) -> bool:
        if not self.client:
            return False
        url = self.operational_settings.google_sheets_url or getattr(settings, "GOOGLE_SHEETS_URL", "")
        if not url:
            return False
        return bool(extract_sheet_id(url))

    def atualizar_status(
        self,
        nome_colaborador: str,
        atualizacoes: dict[str, str],
        mes_ref: int | None = None,
        ano_ref: int | None = None,
        email: str = "",
        login_ad: str = "",
    ) -> bool:
        """
        Localiza o colaborador na planilha e atualiza as colunas.
        Tenta casar primeiro por nome, depois por email e por login AD.
        """
        if not self.is_configured():
            logger.info("GoogleSheetsWritebackService nao configurado (sem client ou URL).")
            return False

        nome_alvo = (nome_colaborador or "").strip().lower()
        email_alvo = (email or "").strip().lower()
        login_alvo = (login_ad or "").strip().lower()
        logger.info(
            "Writeback iniciado. nome=%s email=%s login=%s mes_ref=%s ano_ref=%s atualizacoes=%s",
            nome_colaborador,
            email,
            login_ad,
            mes_ref,
            ano_ref,
            atualizacoes,
        )
        if not nome_alvo and not email_alvo and not login_alvo:
            logger.warning("Writeback abortado: sem nome, email ou login para localizar linha.")
            return False

        url = self.operational_settings.google_sheets_url or getattr(settings, "GOOGLE_SHEETS_URL", "")
        sheet_id = extract_sheet_id(url)

        try:
            spreadsheet = self.client.open_by_key(sheet_id)
        except Exception as exc:
            logger.exception("Falha ao abrir planilha pelo ID %s: %s", sheet_id, exc)
            return False

        worksheets = list(spreadsheet.worksheets())

        if mes_ref and ano_ref:
            target_worksheets = [ws for ws in worksheets if self._extract_month_year(ws.title) == (mes_ref, ano_ref)]
            if target_worksheets:
                worksheets = target_worksheets
                logger.info(
                    "Filtrado abas especificas para o alvo %02d/%d: %s",
                    mes_ref,
                    ano_ref,
                    [ws.title for ws in worksheets],
                )
            else:
                logger.warning("Nenhuma aba encontrada para %02d/%d. O writeback procurara em todas.", mes_ref, ano_ref)

        for worksheet in reversed(worksheets):
            try:
                all_values = worksheet.get_all_values()
                if not all_values:
                    continue

                headers = all_values[0]
                header_lookup = {h.strip().upper(): idx for idx, h in enumerate(headers) if h}

                nome_col_idx = self._find_header_index(
                    header_lookup,
                    ["NOME", "FUNCIONARIO", "FUNCIONARIO(A)", "COLABORADOR"],
                )
                email_col_idx = self._find_header_index(
                    header_lookup,
                    ["EMAIL", "E-MAIL", "EMAIL CORPORATIVO", "CORREIO"],
                )
                login_col_idx = self._find_header_index(
                    header_lookup,
                    ["LOGIN AD", "LOGIN", "USUARIO AD", "USERNAME"],
                )

                if nome_col_idx is None and email_col_idx is None and login_col_idx is None:
                    logger.info("Aba '%s' ignorada: sem colunas de identificacao conhecidas.", worksheet.title)
                    continue

                row_found = None
                for row_idx, row in enumerate(all_values):
                    if row_idx == 0:
                        continue

                    cell_nome = self._cell_value(row, nome_col_idx)
                    cell_email = self._cell_value(row, email_col_idx)
                    cell_login = self._cell_value(row, login_col_idx)

                    if (
                        (nome_alvo and cell_nome == nome_alvo)
                        or (email_alvo and cell_email == email_alvo)
                        or (login_alvo and cell_login == login_alvo)
                    ):
                        row_found = row_idx + 1
                        logger.info(
                            "Linha encontrada na aba '%s'. row=%s nome=%s email=%s login=%s",
                            worksheet.title,
                            row_found,
                            cell_nome,
                            cell_email,
                            cell_login,
                        )
                        break

                if row_found:
                    cells_to_update = []
                    for system_name, new_status in atualizacoes.items():
                        col_name = system_name.upper()
                        if col_name in header_lookup:
                            col_idx = header_lookup[col_name] + 1
                            normalized_status = self._normalize_sheet_status(new_status)
                            logger.info(
                                "Preparando update. aba='%s' row=%s coluna=%s valor_original=%s valor_final=%s",
                                worksheet.title,
                                row_found,
                                col_name,
                                new_status,
                                normalized_status,
                            )
                            cells_to_update.append(
                                gspread.Cell(
                                    row=row_found,
                                    col=col_idx,
                                    value=normalized_status,
                                )
                            )
                        else:
                            logger.warning(
                                "Coluna '%s' nao encontrada na aba '%s'. Cabecalhos=%s",
                                col_name,
                                worksheet.title,
                                list(header_lookup.keys()),
                            )

                    if cells_to_update:
                        worksheet.update_cells(cells_to_update)
                        logger.info(
                            "Status de '%s' atualizado na aba '%s': %s",
                            nome_colaborador or email or login_ad,
                            worksheet.title,
                            atualizacoes,
                        )
                        return True

                    logger.warning("Colunas alvo nao encontradas na aba '%s'.", worksheet.title)
                else:
                    logger.info(
                        "Nenhuma linha correspondente na aba '%s' para nome=%s email=%s login=%s",
                        worksheet.title,
                        nome_colaborador,
                        email,
                        login_ad,
                    )
            except Exception as exc:
                logger.exception("Erro ao processar aba %s: %s", getattr(worksheet, "title", "desconhecida"), exc)

        logger.info(
            "Colaborador nao encontrado em nenhuma aba. nome=%s email=%s login=%s",
            nome_colaborador,
            email,
            login_ad,
        )
        return False

    def _find_header_index(self, header_lookup: dict[str, int], candidates: list[str]) -> int | None:
        normalized_lookup = {self._normalize_header(key): value for key, value in header_lookup.items()}
        for candidate in candidates:
            normalized_candidate = self._normalize_header(candidate)
            if normalized_candidate in normalized_lookup:
                return normalized_lookup[normalized_candidate]
        return None

    def _normalize_header(self, value: str) -> str:
        normalized = (value or "").strip().upper()
        replacements = {
            "Á": "A",
            "À": "A",
            "Â": "A",
            "Ã": "A",
            "É": "E",
            "Ê": "E",
            "Í": "I",
            "Ó": "O",
            "Ô": "O",
            "Õ": "O",
            "Ú": "U",
            "Ç": "C",
        }
        for source, target in replacements.items():
            normalized = normalized.replace(source, target)
        return normalized

    def _cell_value(self, row: list[str], index: int | None) -> str:
        if index is None or len(row) <= index:
            return ""
        return str(row[index]).strip().lower()

    def _normalize_sheet_status(self, status: str) -> str:
        normalized = (status or "").strip().upper()
        mapping = {
            "LIBERADO": "Liberado",
            "LIBERADA": "Liberado",
            "BLOQUEADO": "Bloqueado",
            "BLOQUEADA": "Bloqueado",
            "NP": "np",
            "NB": "nb",
        }
        if normalized in mapping:
            return mapping[normalized]
        return (status or "").strip()

    def _extract_month_year(self, sheet_name: str) -> tuple[int, int]:
        months = {
            "JANEIRO": 1,
            "FEVEREIRO": 2,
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
        upper_name = self._normalize_header(sheet_name)
        month = next((value for key, value in months.items() if key in upper_name), datetime.now().month)

        four_digits = re.search(r"(20\d{2})", sheet_name)
        if four_digits:
            return month, int(four_digits.group(1))

        two_digits = re.search(r"(\d{2})$", sheet_name)
        if two_digits:
            year = int(two_digits.group(1))
            return month, 2000 + year if year <= 30 else 1900 + year

        return month, datetime.now().year
