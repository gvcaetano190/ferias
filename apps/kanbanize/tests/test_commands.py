from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from apps.kanbanize.services import KanbanizeArrivalCommandService


class KanbanizeArrivalCommandServiceTests(SimpleTestCase):
    @mock.patch("apps.kanbanize.services.KanbanizeAPI")
    @mock.patch("apps.kanbanize.services.OperationalSettings.get_solo")
    def test_execute_moves_card_when_single_match(
        self,
        settings_mock,
        api_cls,
    ) -> None:
        settings_mock.return_value = SimpleNamespace(
            kanbanize_base_url="https://fmimpressosltda.kanbanize.com",
            kanbanize_api_key="secret",
            kanbanize_board_id=75,
            kanbanize_checklist_contact="5511971001919",
        )
        api = api_cls.return_value
        api.buscar_cards_simples.return_value = {
            "sucesso": True,
            "dados": [
                {"card_id": 73931, "title": "PRINTI715 - Joao", "board_id": 75, "workflow_id": 213, "column_id": 1455}
            ],
            "paginacao": {"all_pages": 1, "current_page": 1},
        }
        api.mover_card.return_value = {"sucesso": True}

        service = KanbanizeArrivalCommandService()
        with mock.patch.object(
            service,
            "_resolve_flow",
            return_value={"workflow_id": 213, "source_column_id": 1455, "target_column_id": 1453},
        ):
            result = service.execute("PRINTI715")

        self.assertTrue(result.success)
        self.assertEqual(
            result.message,
            "Máquina PRINTI715 - Joao movida para Done.\n@5511971001919 favor fazer o checklist de devolução.",
        )
        self.assertEqual(result.mentioned, ["5511971001919"])
        api.mover_card.assert_called_once_with(
            card_id=73931,
            board_id=75,
            workflow_id=213,
            column_id=1453,
        )

    @mock.patch("apps.kanbanize.services.KanbanizeAPI")
    @mock.patch("apps.kanbanize.services.OperationalSettings.get_solo")
    def test_execute_returns_error_when_multiple_matches(
        self,
        settings_mock,
        api_cls,
    ) -> None:
        settings_mock.return_value = SimpleNamespace(
            kanbanize_base_url="https://fmimpressosltda.kanbanize.com",
            kanbanize_api_key="secret",
            kanbanize_board_id=75,
            kanbanize_checklist_contact="5511971001919",
        )
        api = api_cls.return_value
        api.buscar_cards_simples.return_value = {
            "sucesso": True,
            "dados": [
                {"card_id": 73931, "title": "PRINTI715 - Joao"},
                {"card_id": 74210, "title": "PRINTI715 - Maria"},
            ],
            "paginacao": {"all_pages": 1, "current_page": 1},
        }

        service = KanbanizeArrivalCommandService()
        with mock.patch.object(
            service,
            "_resolve_flow",
            return_value={"workflow_id": 213, "source_column_id": 1455, "target_column_id": 1453},
        ):
            result = service.execute("PRINTI715")

        self.assertFalse(result.success)
        self.assertIn("encontrei mais de 1 card", result.message)
        self.assertIn("[73931] PRINTI715 - Joao", result.message)
        self.assertIn("[74210] PRINTI715 - Maria", result.message)
        api.mover_card.assert_not_called()
