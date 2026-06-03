from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from time import sleep

from django.conf import settings
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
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
    matched_row_text: str | None = None
    needs_auth: bool = False
    auth_url: str | None = None
    auth_session_id: str | None = None


class DocuSignAuthRequired(RuntimeError):
    def __init__(self, *, message: str, auth_url: str, auth_session_id: str) -> None:
        super().__init__(message)
        self.message = message
        self.auth_url = auth_url
        self.auth_session_id = auth_session_id


class DocuSignAuthSessionManager:
    _sessions: dict[str, dict] = {}
    _lock = threading.Lock()

    def __init__(self) -> None:
        self.signer = TimestampSigner(salt=settings.DOCUSIGN_AUTH_SIGNING_SALT)

    def build_auth_url(self, *, auth_session_id: str) -> str:
        token = self.signer.sign(auth_session_id)
        base = str(settings.DOCUSIGN_AUTH_BASE_URL).rstrip("/")
        return f"{base}/lang/docusign/auth/{token}/"

    def create_auth_request(self) -> tuple[str, str]:
        auth_session_id = uuid.uuid4().hex
        with self._lock:
            self._sessions[auth_session_id] = {
                "status": "created",
                "started_event": threading.Event(),
                "done_event": threading.Event(),
                "finish_requested": False,
                "error": "",
            }
        return auth_session_id, self.build_auth_url(auth_session_id=auth_session_id)

    def attach_resume_context(self, auth_session_id: str, *, user_key: str, session_key: str) -> None:
        with self._lock:
            session = self._sessions.get(auth_session_id)
            if session is None:
                return
            session["resume_context"] = {"user_key": user_key, "session_key": session_key}

    def resolve_token(self, token: str, *, max_age_seconds: int = 3600) -> str:
        try:
            return str(self.signer.unsign(token, max_age=max_age_seconds))
        except (BadSignature, SignatureExpired) as exc:
            raise ValueError("Link de autenticacao invalido ou expirado.") from exc

    def ensure_browser_session(self, auth_session_id: str) -> dict:
        with self._lock:
            session = self._sessions.get(auth_session_id)
            if not session:
                raise ValueError("Sessao de autenticacao nao encontrada.")
            if session.get("status") in {"starting", "started"}:
                return session
            session["status"] = "starting"

        threading.Thread(
            target=self._run_auth_browser_session,
            kwargs={"auth_session_id": auth_session_id},
            daemon=True,
            name=f"docusign-auth-{auth_session_id[:8]}",
        ).start()
        started_event = session.get("started_event")
        if started_event is not None:
            started_event.wait(timeout=15)
        with self._lock:
            session = self._sessions.get(auth_session_id)
            if not session:
                raise ValueError("Sessao de autenticacao encerrada.")
            if session.get("status") == "error":
                raise ValueError(str(session.get("error") or "Falha ao abrir autenticacao do DocuSign."))
            return session

    def _run_auth_browser_session(self, *, auth_session_id: str) -> None:
        service = DocuSignService()
        playwright = None
        context = None
        try:
            state_file = Path(settings.DOCUSIGN_STATE_FILE)
            state_file.parent.mkdir(parents=True, exist_ok=True)
            profile_dir = Path(settings.DOCUSIGN_BROWSER_PROFILE_DIR)
            profile_dir.mkdir(parents=True, exist_ok=True)
            playwright = sync_playwright().start()
            context = playwright.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                headless=False,
                accept_downloads=True,
            )
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(settings.DOCUSIGN_HOME_URL, wait_until="domcontentloaded")
            with self._lock:
                session = self._sessions.get(auth_session_id)
                if not session:
                    return
                session["status"] = "started"
                started_event = session.get("started_event")
                if started_event is not None:
                    started_event.set()

            for _ in range(300):
                with self._lock:
                    session = self._sessions.get(auth_session_id)
                    if not session:
                        return
                    finish_requested = bool(session.get("finish_requested"))
                service._dismiss_initial_popups(page)
                if service._is_authenticated_page(page) or finish_requested:
                    if not service._is_authenticated_page(page):
                        sleep(2)
                        continue
                    context.storage_state(path=str(state_file))
                    with self._lock:
                        session = self._sessions.get(auth_session_id) or {}
                        resume_context = dict(session.get("resume_context") or {})
                        done_event = session.get("done_event")
                        session["status"] = "finalized"
                        if done_event is not None:
                            done_event.set()
                    self._close_session(auth_session_id, session=session, stop_playwright=False)
                    if resume_context:
                        try:
                            from apps.lang.whatsapp_service import LangWhatsappService
                            LangWhatsappService().resume_external_auth_session(
                                auth_session_id=auth_session_id,
                                user_key=str(resume_context.get("user_key") or ""),
                                session_key=str(resume_context.get("session_key") or ""),
                            )
                        except Exception:
                            pass
                    return
                sleep(2)
        except Exception as exc:
            with self._lock:
                session = self._sessions.get(auth_session_id)
                if session is not None:
                    session["status"] = "error"
                    session["error"] = str(exc)
                    event = session.get("started_event")
                    if event is not None:
                        event.set()
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if playwright is not None:
                try:
                    playwright.stop()
                except Exception:
                    pass

    def finalize(self, auth_session_id: str) -> None:
        with self._lock:
            session = self._sessions.get(auth_session_id)
        if not session:
            raise ValueError("Sessao de autenticacao nao encontrada.")
        if session.get("status") == "finalized":
            return
        if session.get("status") not in {"starting", "started"}:
            raise ValueError("A autenticacao ainda nao foi iniciada.")

        session["finish_requested"] = True
        done_event = session.get("done_event")
        if done_event is not None and done_event.wait(timeout=30):
            return
        raise ValueError("Ainda nao consegui detectar a Home autenticada do DocuSign.")

    def _close_session(self, auth_session_id: str, *, session: dict | None = None, stop_playwright: bool = True) -> None:
        if session is None:
            with self._lock:
                session = self._sessions.pop(auth_session_id, None)
        else:
            with self._lock:
                self._sessions.pop(auth_session_id, None)
        if not session:
            return
        for key in ("page", "context", "browser"):
            handle = session.get(key)
            if handle is None:
                continue
            try:
                handle.close()
            except Exception:
                pass
        playwright = session.get("playwright")
        if stop_playwright and playwright is not None:
            try:
                playwright.stop()
            except Exception:
                pass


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
        profile_dir: Path | None = None,
        downloads_dir: Path | None = None,
    ) -> None:
        self.home_url = home_url or settings.DOCUSIGN_HOME_URL
        self.state_file = Path(state_file or settings.DOCUSIGN_STATE_FILE)
        self.profile_dir = Path(profile_dir or settings.DOCUSIGN_BROWSER_PROFILE_DIR)
        self.downloads_dir = Path(downloads_dir or settings.DOCUSIGN_DOWNLOAD_DIR)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)

    def process_term(self, term: str) -> DocuSignSearchResult:
        results = self.process_terms([term], download_completed=True)
        return results[0]

    def process_terms(
        self,
        terms: list[str],
        *,
        download_completed: bool = False,
    ) -> list[DocuSignSearchResult]:
        if not self.state_file.exists() and not self._has_persistent_profile():
            auth_result = self._build_auth_required_result(
                term=terms[0] if terms else "",
                message="A sessao do DocuSign nao foi encontrada ou expirou.",
            )
            return [auth_result for _ in terms] or [auth_result]

        with sync_playwright() as playwright:
            browser = None
            if self.state_file.exists():
                browser = playwright.chromium.launch(headless=getattr(settings, "DOCUSIGN_HEADLESS", False))
                context = browser.new_context(
                    storage_state=str(self.state_file),
                    accept_downloads=True,
                )
            else:
                try:
                    context = playwright.chromium.launch_persistent_context(
                        user_data_dir=str(self.profile_dir),
                        headless=getattr(settings, "DOCUSIGN_HEADLESS", False),
                        accept_downloads=True,
                    )
                except Exception:
                    auth_result = self._build_auth_required_result(
                        term=terms[0] if terms else "",
                        message=(
                            "A sessao do DocuSign foi encontrada, mas a janela de login ainda parece estar aberta. "
                            "Feche a janela do DocuSign e tente a consulta novamente."
                        ),
                    )
                    return [auth_result for _ in terms] or [auth_result]
            page = context.new_page()
            try:
                self._ensure_sent_documents_view(page)
                results = [
                    self._inspect_term(page, term, download_completed=download_completed)
                    for term in terms
                ]
                try:
                    context.storage_state(path=str(self.state_file))
                except Exception:
                    pass
                return results
            except DocuSignAuthRequired as exc:
                auth_result = DocuSignSearchResult(
                    term=terms[0] if terms else "",
                    status="needs_auth",
                    message=exc.message,
                    needs_auth=True,
                    auth_url=exc.auth_url,
                    auth_session_id=exc.auth_session_id,
                )
                return [auth_result for _ in terms] or [auth_result]
            finally:
                self._safe_close_context(context)
                if browser is not None:
                    browser.close()

    def _has_persistent_profile(self) -> bool:
        return (self.profile_dir / "Default" / "Cookies").exists()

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
        if self._is_login_page(page):
            auth_exc, _auth_session_id = self._auth_required_error(
                "A sessao do DocuSign expirou e caiu na tela de login."
            )
            raise auth_exc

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

    def _is_login_page(self, page: Page) -> bool:
        url = (page.url or "").lower()
        if any(marker in url for marker in ("login", "signin", "accounts.docusign.com")):
            return True
        try:
            login_button = page.get_by_role(
                "button",
                name=re.compile("entrar|login|sign in", re.IGNORECASE),
            )
            if login_button.is_visible(timeout=1500):
                return True
        except Exception:
            pass
        try:
            return page.get_by_role("textbox", name=re.compile("email|e-mail", re.IGNORECASE)).is_visible(timeout=1000)
        except Exception:
            return False

    def _is_authenticated_page(self, page: Page) -> bool:
        if self._is_login_page(page):
            return False
        url = (page.url or "").lower()
        if "apps.docusign.com/send/" in url or url.startswith(self.home_url.lower()):
            return True
        positive_checks = (
            ("link", "Inicio"),
            ("link", "Acordos"),
            ("link", "Modelos"),
            ("link", "Relatórios"),
        )
        for role, name in positive_checks:
            try:
                if page.get_by_role(role, name=name).is_visible(timeout=1000):
                    return True
            except Exception:
                pass
        try:
            page.locator("text=BOAS-VINDAS").wait_for(timeout=1000)
            return True
        except Exception:
            pass
        try:
            body = page.locator("body").inner_text(timeout=1000)
            return "BOAS-VINDAS" in body or "Aguardando outros" in body or "Concluido" in body or "Concluído" in body
        except Exception:
            return False

    def _auth_required_error(self, message: str) -> tuple[DocuSignAuthRequired, str]:
        auth_session_id, auth_url = DocuSignAuthSessionManager().create_auth_request()
        return (
            DocuSignAuthRequired(
                message=message,
                auth_url=auth_url,
                auth_session_id=auth_session_id,
            ),
            auth_session_id,
        )

    def _build_auth_required_result(self, *, term: str, message: str) -> DocuSignSearchResult:
        auth_exc, auth_session_id = self._auth_required_error(message)
        return DocuSignSearchResult(
            term=term,
            status="needs_auth",
            message=auth_exc.message,
            needs_auth=True,
            auth_url=auth_exc.auth_url,
            auth_session_id=auth_session_id,
        )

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

    def _get_row_text(self, row: Locator) -> str:
        return normalize_whitespace(row.inner_text())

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

    def _inspect_term(self, page: Page, term: str, *, download_completed: bool = True) -> DocuSignSearchResult:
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
            row_text = self._get_row_text(row)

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
                        matched_row_text=row_text,
                    )

                return DocuSignSearchResult(
                    term=term,
                    status="pending",
                    message=(
                        f"O documento para '{term}' esta PENDENTE, "
                        "mas nao consegui identificar os nomes na tela."
                    ),
                    pending_signers=[],
                    matched_row_text=row_text,
                )

            if status == "completed":
                if not download_completed:
                    return DocuSignSearchResult(
                        term=term,
                        status="completed",
                        message=f"O documento para '{term}' foi encontrado como CONCLUIDO.",
                        matched_row_text=row_text,
                    )
                self._click_document(row, term)
                file_name, target_path = self._download_completed_document(page, term)
                return DocuSignSearchResult(
                    term=term,
                    status="completed",
                    message=f"Sucesso! O arquivo de '{term}' foi salvo como: {file_name}",
                    downloaded_file=file_name,
                    downloaded_path=target_path,
                    matched_row_text=row_text,
                )

            return DocuSignSearchResult(
                term=term,
                status="unknown",
                message=(
                    f"O documento para '{term}' foi encontrado, "
                    "mas o status nao foi reconhecido automaticamente."
                ),
                matched_row_text=row_text,
            )
        except TimeoutError as exc:
            return DocuSignSearchResult(
                term=term,
                status="error",
                message=f"Erro de timeout ao processar '{term}': {exc}",
            )
        except DocuSignAuthRequired as exc:
            return DocuSignSearchResult(
                term=term,
                status="needs_auth",
                message=exc.message,
                needs_auth=True,
                auth_url=exc.auth_url,
                auth_session_id=exc.auth_session_id,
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
