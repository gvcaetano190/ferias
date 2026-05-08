from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from playwright.sync_api import BrowserContext, Locator, Page, TimeoutError, sync_playwright


StatusType = str


@dataclass(slots=True)
class DocuSignSearchResult:
    term: str
    status: StatusType
    message: str
    pending_signers: list[str] | None = None
    downloaded_file: str | None = None
    downloaded_path: Path | None = None


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


class DocuSignTermRouter:
    @staticmethod
    def extract_term(text: str) -> str | None:
        normalized = (text or "").strip().lower()
        for prefix in getattr(settings, "DOCUSIGN_SEARCH_PREFIXES", ("printi",)):
            match = re.fullmatch(
                rf"(?:(?:termo|docusign|docu)\s+)?({re.escape(prefix)}\d+)",
                normalized,
                re.IGNORECASE,
            )
            if match:
                return match.group(1).upper()
        return None


class DocuSignService:
    def __init__(
        self,
        *,
        home_url: str | None = None,
        state_file: Path | None = None,
        downloads_dir: Path | None = None,
    ) -> None:
        self.home_url = home_url or settings.DOCUSIGN_HOME_URL
        self.state_file = Path(state_file or settings.DOCUSIGN_STATE_FILE)
        self.downloads_dir = Path(downloads_dir or settings.DOCUSIGN_DOWNLOAD_DIR)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)

    def process_term(self, term: str) -> DocuSignSearchResult:
        if not self.state_file.exists():
            return DocuSignSearchResult(
                term=term,
                status="error",
                message=(
                    "A sessao do DocuSign nao foi encontrada. "
                    "Atualize o arquivo de sessao em data/docusign/state.json."
                ),
            )

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(
                storage_state=str(self.state_file),
                accept_downloads=True,
            )
            page = context.new_page()
            try:
                self._ensure_sent_documents_view(page)
                result = self._inspect_term(page, term)
                try:
                    context.storage_state(path=str(self.state_file))
                except Exception:
                    pass
                return result
            finally:
                self._safe_close_context(context)
                browser.close()

    def _dismiss_initial_popups(self, page: Page) -> None:
        for button_name in ("Entendi", "Fechar"):
            try:
                page.get_by_role("button", name=button_name).click(timeout=2000)
            except Exception:
                pass

    def _is_sent_documents_view(self, page: Page) -> bool:
        try:
            return page.get_by_role("combobox", name="Pesquisa").is_visible(timeout=2000)
        except Exception:
            return False

    def _ensure_sent_documents_view(self, page: Page) -> None:
        if not page.url.startswith(self.home_url):
            page.goto(self.home_url, wait_until="domcontentloaded")

        self._dismiss_initial_popups(page)

        if not self._is_sent_documents_view(page):
            try:
                page.get_by_role("button", name="Acordos").click(timeout=15000)
            except Exception:
                pass

            try:
                page.get_by_role("button", name="Enviado").click(timeout=5000)
            except Exception:
                pass

        page.get_by_role("combobox", name="Pesquisa").wait_for(timeout=15000)
        page.wait_for_timeout(1500)

    def _reset_to_sent_documents(self, page: Page) -> None:
        try:
            if self._is_sent_documents_view(page):
                return

            try:
                page.go_back(wait_until="domcontentloaded", timeout=10000)
                self._dismiss_initial_popups(page)
                if self._is_sent_documents_view(page):
                    return
            except Exception:
                pass

            self._ensure_sent_documents_view(page)
        except Exception:
            page.goto(self.home_url, wait_until="domcontentloaded")
            self._ensure_sent_documents_view(page)

    def _search_term(self, page: Page, term: str) -> None:
        search_box = page.get_by_role("combobox", name="Pesquisa")
        search_box.click()
        search_box.fill("")
        search_box.fill(term)
        search_box.press("Enter")
        page.wait_for_timeout(4000)

    def _find_document_row(self, page: Page, term: str) -> Locator | None:
        rows = page.locator("tr").filter(has_text=re.compile(term, re.IGNORECASE))
        if rows.count() == 0:
            return None
        return rows.first

    def _get_row_status(self, row: Locator) -> StatusType:
        row_text = normalize_whitespace(row.inner_text())

        if "Concluido" in row_text or "Concluído" in row_text:
            return "completed"
        if "Aguardando" in row_text or "Pendente" in row_text:
            return "pending"
        return "unknown"

    def _click_document(self, row: Locator, term: str) -> None:
        row.get_by_role("button", name=re.compile(term, re.IGNORECASE)).first.click(timeout=10000)

    def _extract_pending_signers_from_details(self, page: Page) -> list[str]:
        page.wait_for_timeout(4000)
        body_lines = [
            line.strip()
            for line in page.locator("body").inner_text().splitlines()
            if line.strip()
        ]

        pending_signers: list[str] = []
        for index, line in enumerate(body_lines):
            if line not in ("Assinatura necessaria", "Assinatura necessária"):
                continue

            for offset in range(1, 5):
                candidate_index = index - offset
                if candidate_index < 0:
                    break

                candidate = body_lines[candidate_index]
                match = re.match(r"^\d+\s+(.+)$", candidate)
                if not match:
                    continue

                signer_name = match.group(1).strip()
                if signer_name not in pending_signers:
                    pending_signers.append(signer_name)
                break

        return pending_signers

    def _extract_pending_signers_from_row(self, row: Locator) -> list[str]:
        row_text = normalize_whitespace(row.inner_text())
        match = re.search(r"Para:\s*(.*?)\s*Aguardando", row_text, re.IGNORECASE)
        if not match:
            return []

        recipients = []
        for name in match.group(1).split(","):
            cleaned = name.strip()
            if cleaned:
                recipients.append(cleaned)
        return recipients

    def _build_download_file_name(self, term: str) -> str:
        sanitized = re.sub(r"[^a-zA-Z0-9_-]+", "_", term).strip("_")
        return f"{sanitized or 'documento'}_documento_concluido.pdf"

    def _download_completed_document(self, page: Page, term: str) -> tuple[str, Path]:
        page.wait_for_timeout(4000)
        page.get_by_role("button", name="Baixar").first.click()
        page.wait_for_timeout(1000)

        for label_text in ("Certificado de conclusao", "Certificado de conclusão"):
            try:
                page.locator("label").filter(has_text=label_text).click(timeout=2000)
                break
            except Exception:
                continue

        with page.expect_download(timeout=60000) as download_info:
            try:
                with page.expect_popup(timeout=5000) as popup_info:
                    page.locator("button:has-text('Baixar')").last.click()
                popup_info.value.close()
            except Exception:
                page.locator("button:has-text('Baixar')").last.click()

        file_name = self._build_download_file_name(term)
        target_path = self.downloads_dir / file_name
        download_info.value.save_as(str(target_path))
        return file_name, target_path

    def _inspect_term(self, page: Page, term: str) -> DocuSignSearchResult:
        try:
            self._reset_to_sent_documents(page)
            self._search_term(page, term)
            row = self._find_document_row(page, term)

            if row is None:
                return DocuSignSearchResult(
                    term=term,
                    status="not_found",
                    message=f"Nao encontrei o documento para '{term}' na pasta Enviado.",
                )

            status = self._get_row_status(row)

            if status == "pending":
                fallback_signers = self._extract_pending_signers_from_row(row)
                self._click_document(row, term)
                pending_signers = self._extract_pending_signers_from_details(page) or fallback_signers

                if pending_signers:
                    return DocuSignSearchResult(
                        term=term,
                        status="pending",
                        message=(
                            f"O documento para '{term}' esta PENDENTE. "
                            f"Falta assinar: {', '.join(pending_signers)}"
                        ),
                        pending_signers=pending_signers,
                    )

                return DocuSignSearchResult(
                    term=term,
                    status="pending",
                    message=(
                        f"O documento para '{term}' esta PENDENTE, "
                        "mas nao consegui identificar os nomes na tela."
                    ),
                    pending_signers=[],
                )

            if status == "completed":
                self._click_document(row, term)
                file_name, target_path = self._download_completed_document(page, term)
                return DocuSignSearchResult(
                    term=term,
                    status="completed",
                    message=f"Sucesso! O arquivo de '{term}' foi salvo como: {file_name}",
                    downloaded_file=file_name,
                    downloaded_path=target_path,
                )

            return DocuSignSearchResult(
                term=term,
                status="unknown",
                message=(
                    f"O documento para '{term}' foi encontrado, "
                    "mas o status nao foi reconhecido automaticamente."
                ),
            )
        except TimeoutError as exc:
            return DocuSignSearchResult(
                term=term,
                status="error",
                message=f"Erro de timeout ao processar '{term}': {exc}",
            )
        except Exception as exc:
            return DocuSignSearchResult(
                term=term,
                status="error",
                message=f"Erro ao processar '{term}': {exc}",
            )

    @staticmethod
    def _safe_close_context(context: BrowserContext) -> None:
        try:
            context.close()
        except Exception:
            pass
