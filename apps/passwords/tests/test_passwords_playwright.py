from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.utils import timezone

from playwright.sync_api import sync_playwright

from apps.passwords.views import PasswordListCreateView


class _PasswordFlowServiceStub:
    def __init__(self) -> None:
        self.next_pk = 101
        self.collaborator = SimpleNamespace(
            pk=77,
            nome="Teste Playwright",
            email="teste@printi.com.br",
            login_ad="teste.playwright",
            departamento="Tecnologia",
            gestor="Gestor Teste",
            pessoa_email="teste@printi.com.br",
            gestor_email="gestor@printi.com.br",
        )
        self.links: list[SimpleNamespace] = []

    def recent_links(self, limit: int = 30, query: str = ""):
        items = list(self.links)
        if query:
            normalized = query.lower()
            items = [
                item
                for item in items
                if normalized in (item.nome_pessoa or "").lower()
                or normalized in (item.gestor_pessoa or "").lower()
                or normalized in (item.pessoa_email or "").lower()
                or normalized in (item.gestor_email or "").lower()
            ]
        return items[:limit]

    def search_collaborators(self, query: str, limit: int = 8):
        normalized = (query or "").strip().lower()
        if normalized and normalized in self.collaborator.nome.lower():
            return [self.collaborator]
        return []

    def create_link(
        self,
        *,
        secret_payload: str,
        descricao: str,
        ttl_seconds: int,
        username: str,
        nome_pessoa: str = "",
        gestor_pessoa: str = "",
        finalidade: str = "Acesso Temporario",
    ):
        now = timezone.now()
        link = SimpleNamespace(
            pk=self.next_pk,
            finalidade=finalidade,
            nome_pessoa=nome_pessoa or self.collaborator.nome,
            pessoa_email=self.collaborator.email,
            gestor_pessoa=gestor_pessoa or self.collaborator.gestor,
            gestor_email=self.collaborator.gestor_email,
            status_label="Pendente",
            status_style="bg-amber-100 text-amber-700",
            senha_usada=secret_payload,
            link_url=f"https://eu.onetimesecret.com/secret/teste-playwright-{self.next_pk}",
            ttl_label="7d",
            expires_at=now,
            remaining_label="7d",
            criado_em=now,
            metadata_key=f"meta-playwright-{self.next_pk}",
            status_feedback="",
            ttl_seconds=ttl_seconds,
            usuario_criador=username,
            descricao=descricao,
            visualizado=False,
        )
        self.next_pk += 1
        self.links.insert(0, link)
        return link

    def check_status(self, pk: int):
        link = next(item for item in self.links if item.pk == pk)
        link.status_label = "Visualizado"
        link.status_style = "bg-emerald-100 text-emerald-700"
        link.status_feedback = "Link ja visualizado."
        link.visualizado = True
        return link, {"success": True, "viewed": True, "raw_state": "viewed"}


class _CollaboratorRepositoryStub:
    def __init__(self, service: _PasswordFlowServiceStub) -> None:
        self.service = service

    def get_by_id(self, collaborator_id: int):
        if int(collaborator_id) == self.service.collaborator.pk:
            return self.service.collaborator
        return None

    def get_by_name(self, nome: str):
        normalized = (nome or "").strip().lower()
        if normalized == self.service.collaborator.nome.lower():
            return self.service.collaborator
        if normalized == self.service.collaborator.gestor.lower():
            return SimpleNamespace(email=self.service.collaborator.gestor_email)
        return None

    def get_email_by_name(self, nome: str) -> str:
        collaborator = self.get_by_name(nome)
        return (collaborator.email or "").strip() if collaborator and getattr(collaborator, "email", "") else ""


class PasswordsPagePlaywrightTests(StaticLiveServerTestCase):
    host = "127.0.0.1"

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.video_dir = Path("C:/ferias/artifacts/playwright/passwords")
        cls.video_dir.mkdir(parents=True, exist_ok=True)

    def setUp(self) -> None:
        super().setUp()
        user_model = get_user_model()
        self.password = "SenhaForte123!"
        self.user = user_model.objects.create_user(
            username="playwright-user",
            password=self.password,
            is_staff=True,
        )

        self.password_service = _PasswordFlowServiceStub()
        self.collaborator_repository = _CollaboratorRepositoryStub(self.password_service)

        self.password_service_patcher = mock.patch.object(
            PasswordListCreateView,
            "password_service",
            self.password_service,
        )
        self.view_service_patcher = mock.patch(
            "apps.passwords.views.PasswordManagementService",
            return_value=self.password_service,
        )
        self.form_repository_patcher = mock.patch(
            "apps.passwords.forms.ColaboradorRepository",
            return_value=self.collaborator_repository,
        )
        self.shared_repository_patcher = mock.patch(
            "apps.shared.services.passwords.ColaboradorRepository",
            return_value=self.collaborator_repository,
        )

        self.password_service_patcher.start()
        self.view_service_patcher.start()
        self.form_repository_patcher.start()
        self.shared_repository_patcher.start()

        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(
            base_url=self.live_server_url,
            viewport={"width": 1440, "height": 960},
            record_video_dir=str(self.video_dir),
            record_video_size={"width": 1280, "height": 720},
        )
        self.context.grant_permissions(["clipboard-read", "clipboard-write"])
        self.page = self.context.new_page()

    def tearDown(self) -> None:
        if getattr(self, "page", None) is not None:
            self.page.close()
        if getattr(self, "context", None) is not None:
            self.context.close()
        if getattr(self, "browser", None) is not None:
            self.browser.close()
        if getattr(self, "playwright", None) is not None:
            self.playwright.stop()
        self.shared_repository_patcher.stop()
        self.form_repository_patcher.stop()
        self.view_service_patcher.stop()
        self.password_service_patcher.stop()
        super().tearDown()

    def _login(self) -> None:
        self.page.goto(f"{self.live_server_url}/login/")
        self.page.locator('input[name="username"]').fill(self.user.username)
        self.page.locator('input[name="password"]').fill(self.password)
        self.page.get_by_role("button", name="Acessar").click()
        self.page.wait_for_url(f"{self.live_server_url}/dashboard/")

    def test_generate_link_then_copy_and_check_status(self) -> None:
        self._login()
        self.page.goto(f"{self.live_server_url}/passwords/")
        self.page.wait_for_function("() => typeof window.htmx !== 'undefined'")

        self.page.locator("#id_senha").fill("SenhaTemporaria!2026")
        self.page.locator("#id_nome_pessoa").fill("Teste")
        self.page.get_by_role("button", name="Teste Playwright").click()
        self.page.locator("#id_descricao").fill("Fluxo automatizado com Playwright")
        self.page.get_by_role("button", name="Criar link").click()

        self.page.wait_for_url(f"{self.live_server_url}/passwords/")
        card = self.page.locator("#password-link-101")
        self.assertTrue(card.is_visible())
        self.assertTrue(card.get_by_text("Teste Playwright", exact=True).is_visible())

        link_button = card.get_by_role("button", name="Copiar link")
        secret_button = card.get_by_role("button", name="Copiar conteudo")

        link_button.click()
        self.page.wait_for_timeout(250)
        self.assertEqual(
            self.page.evaluate("() => navigator.clipboard.readText()"),
            "https://eu.onetimesecret.com/secret/teste-playwright-101",
        )

        secret_button.click()
        self.page.wait_for_timeout(250)
        self.assertEqual(
            self.page.evaluate("() => navigator.clipboard.readText()"),
            "SenhaTemporaria!2026",
        )

        status_button = card.get_by_role("button", name="Consultar status")
        status_button.click()
        self.page.wait_for_selector("text=Link ja visualizado.")
        self.assertTrue(card.get_by_text("Visualizado", exact=True).is_visible())

        video = self.page.video
        self.page.close()
        self.page = None
        self.context.close()
        self.context = None
        self.assertTrue(Path(video.path()).exists())
