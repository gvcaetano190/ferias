from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps.docusign.services import DocuSignService, DocuSignTermRouter


class DocuSignTermRouterTests(SimpleTestCase):
    @override_settings(DOCUSIGN_SEARCH_PREFIXES=("printi",))
    def test_extract_term_accepts_printi_code(self) -> None:
        self.assertEqual(DocuSignTermRouter.extract_term("printi823"), "PRINTI823")

    @override_settings(DOCUSIGN_SEARCH_PREFIXES=("printi",))
    def test_extract_term_accepts_prefixed_message(self) -> None:
        self.assertEqual(DocuSignTermRouter.extract_term("termo printi823"), "PRINTI823")

    @override_settings(DOCUSIGN_SEARCH_PREFIXES=("printi",))
    def test_extract_term_rejects_unrelated_message(self) -> None:
        self.assertIsNone(DocuSignTermRouter.extract_term("buscar printi823"))


class DocuSignServiceTests(SimpleTestCase):
    def test_process_term_returns_error_when_state_file_is_missing(self) -> None:
        with TemporaryDirectory() as temp_dir:
            service = DocuSignService(
                state_file=Path(temp_dir) / "missing-state.json",
                profile_dir=Path(temp_dir) / "missing-profile",
                downloads_dir=Path(temp_dir) / "downloads",
            )

            result = service.process_term("PRINTI823")

        self.assertEqual(result.status, "needs_auth")
        self.assertTrue(result.needs_auth)
        self.assertIn("sessao do DocuSign", result.message)
        self.assertIn("/lang/docusign/auth/", result.auth_url or "")
        self.assertTrue(result.auth_session_id)

    def test_process_term_returns_needs_auth_when_saved_session_expires(self) -> None:
        with TemporaryDirectory() as temp_dir:
            service = DocuSignService(
                state_file=Path(temp_dir) / "state.json",
                profile_dir=Path(temp_dir) / "profile",
                downloads_dir=Path(temp_dir) / "downloads",
            )
            service.state_file.write_text("{}", encoding="utf-8")

            with mock.patch("apps.docusign.services.sync_playwright") as sync_playwright_mock:
                playwright = sync_playwright_mock.return_value.__enter__.return_value
                browser = playwright.chromium.launch.return_value
                context = browser.new_context.return_value
                context.new_page.return_value = mock.Mock()
                with mock.patch.object(
                    service,
                    "_ensure_sent_documents_view",
                    side_effect=service._auth_required_error("A sessao do DocuSign expirou.")[0],
                ):
                    result = service.process_term("PRINTI123")

        self.assertEqual(result.status, "needs_auth")
        self.assertTrue(result.needs_auth)
