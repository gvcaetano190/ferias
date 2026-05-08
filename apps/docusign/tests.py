from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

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
                downloads_dir=Path(temp_dir) / "downloads",
            )

            result = service.process_term("PRINTI823")

        self.assertEqual(result.status, "error")
        self.assertIn("sessao do DocuSign", result.message)
