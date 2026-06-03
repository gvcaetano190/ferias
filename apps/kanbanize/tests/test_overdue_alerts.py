from __future__ import annotations

from datetime import datetime, timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.models import OperationalSettings
from apps.kanbanize.models import KanbanizeAlertAudit, KanbanizeAlertState
from apps.kanbanize.services import KanbanizeAlertSnoozeService, KanbanizeOverdueReturnAlertService


class KanbanizeOverdueReturnAlertServiceTests(TestCase):
    def setUp(self) -> None:
        KanbanizeAlertAudit.objects.all().delete()
        KanbanizeAlertState.objects.all().delete()
        settings = OperationalSettings.get_solo()
        settings.kanbanize_base_url = "https://fmimpressosltda.kanbanize.com"
        settings.kanbanize_api_key = "secret"
        settings.kanbanize_board_id = 75
        settings.kanbanize_checklist_contact = "5511987829405"
        settings.kanbanize_overdue_contact = "11987829405"
        settings.kanbanize_person_name_field_id = 551
        settings.save()

    @override_settings(BOT_ALLOWED_GROUP="120363423378738083@g.us")
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService._send_text")
    @mock.patch("apps.kanbanize.services.KanbanizeAPI")
    def test_run_sends_alert_for_overdue_card(
        self,
        api_cls,
        reply_mock,
    ) -> None:
        api = api_cls.return_value
        api.descobrir_estrutura_board.return_value = {"sucesso": True, "dados": {}}
        api.buscar_detalhe_unico.return_value = {
            "sucesso": True,
            "dados": {
                "custom_fields": [
                    {"field_id": 551, "display_value": "Kevin Silva de Melo Santos"},
                ]
            },
        }

        service = KanbanizeOverdueReturnAlertService()
        with mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._resolve_flow",
            return_value={"workflow_id": 213, "source_column_id": 1455, "target_column_id": 1453},
        ), mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._listar_cards_coluna",
            return_value={
                "sucesso": True,
                "dados": [
                    {
                        "card_id": 72888,
                        "title": "PRINTI656",
                        "created_at": (
                            timezone.now() - timedelta(days=8, hours=1)
                        ).isoformat(),
                        "in_current_position_since": (
                            timezone.now() - timedelta(days=8, hours=1)
                        ).isoformat(),
                    }
                ],
            },
        ), mock.patch.object(
            service,
            "_is_allowed_notification_day",
            return_value=True,
        ):
            result = service.run(notify=True)

        self.assertEqual(result["alerts_sent"], 1)
        self.assertEqual(KanbanizeAlertAudit.objects.count(), 1)
        reply_mock.assert_called_once()
        message = reply_mock.call_args.kwargs["text"]
        self.assertIn("Alerta de devolução pendente", message)
        self.assertIn("Máquina: PRINTI656", message)
        self.assertIn("Pessoa: Kevin Silva de Melo Santos", message)
        self.assertIn("@5511987829405", message)
        self.assertEqual(reply_mock.call_args.kwargs["mentioned"], ["11987829405"])

    @override_settings(BOT_ALLOWED_GROUP="120363423378738083@g.us")
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService._send_text")
    @mock.patch("apps.kanbanize.services.KanbanizeAPI")
    def test_run_sends_alert_when_card_reaches_five_days(
        self,
        api_cls,
        reply_mock,
    ) -> None:
        api = api_cls.return_value
        api.buscar_detalhe_unico.return_value = {
            "sucesso": True,
            "dados": {
                "custom_fields": [
                    {"field_id": 551, "display_value": "Kevin Silva de Melo Santos"},
                ]
            },
        }

        service = KanbanizeOverdueReturnAlertService()
        with mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._resolve_flow",
            return_value={"workflow_id": 213, "source_column_id": 1455, "target_column_id": 1453},
        ), mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._listar_cards_coluna",
            return_value={
                "sucesso": True,
                "dados": [
                    {
                        "card_id": 72888,
                        "title": "PRINTI656",
                        "created_at": (
                            timezone.now() - timedelta(days=5, hours=1)
                        ).isoformat(),
                        "in_current_position_since": (
                            timezone.now() - timedelta(days=5, hours=1)
                        ).isoformat(),
                    }
                ],
            },
        ), mock.patch.object(
            service,
            "_is_allowed_notification_day",
            return_value=True,
        ):
            result = service.run(notify=True)

        self.assertEqual(result["alerts_sent"], 1)
        reply_mock.assert_called_once()
        message = reply_mock.call_args.kwargs["text"]
        self.assertIn("Tempo desde a criação do card: 5 dias", message)
        self.assertIn("Pessoa: Kevin Silva de Melo Santos", message)
        self.assertIn("@5511987829405", message)

    @override_settings(BOT_ALLOWED_GROUP="120363423378738083@g.us")
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService._send_text")
    @mock.patch("apps.kanbanize.services.KanbanizeAPI")
    def test_run_counts_from_card_creation_even_after_recent_move(
        self,
        api_cls,
        reply_mock,
    ) -> None:
        api = api_cls.return_value
        api.buscar_detalhe_unico.return_value = {
            "sucesso": True,
            "dados": {
                "custom_fields": [
                    {"field_id": 551, "display_value": "Kevin Silva de Melo Santos"},
                ]
            },
        }

        service = KanbanizeOverdueReturnAlertService()
        with mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._resolve_flow",
            return_value={"workflow_id": 213, "source_column_id": 1455, "target_column_id": 1453},
        ), mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._listar_cards_coluna",
            return_value={
                "sucesso": True,
                "dados": [
                    {
                        "card_id": 72888,
                        "title": "PRINTI656",
                        "created_at": (
                            timezone.now() - timedelta(days=5, hours=1)
                        ).isoformat(),
                        "in_current_position_since": timezone.now().isoformat(),
                    }
                ],
            },
        ), mock.patch.object(
            service,
            "_is_allowed_notification_day",
            return_value=True,
        ):
            result = service.run(notify=True)

        self.assertEqual(result["alerts_sent"], 1)
        reply_mock.assert_called_once()
        message = reply_mock.call_args.kwargs["text"]
        self.assertIn("Tempo desde a criação do card: 5 dias", message)

    @override_settings(BOT_ALLOWED_GROUP="120363423378738083@g.us")
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService._send_text")
    @mock.patch("apps.kanbanize.services.KanbanizeAPI")
    def test_run_skips_duplicate_alert_for_same_position(
        self,
        api_cls,
        reply_mock,
    ) -> None:
        started_at = timezone.now() - timedelta(days=9)
        next_notification_at = timezone.now() + timedelta(days=1)
        KanbanizeAlertState.objects.create(
            alert_type=KanbanizeAlertAudit.ALERT_OVERDUE_RETURN,
            board_id=75,
            card_id=72888,
            workflow_id=213,
            column_id=1455,
            card_title="PRINTI656",
            current_position_since=started_at,
            days_in_column=9,
            next_notification_at=next_notification_at,
            payload={},
        )

        service = KanbanizeOverdueReturnAlertService()
        with mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._resolve_flow",
            return_value={"workflow_id": 213, "source_column_id": 1455, "target_column_id": 1453},
        ), mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._listar_cards_coluna",
            return_value={
                "sucesso": True,
                "dados": [
                    {
                        "card_id": 72888,
                        "title": "PRINTI656",
                        "created_at": started_at.isoformat(),
                        "in_current_position_since": started_at.isoformat(),
                    }
                ],
            },
        ), mock.patch.object(
            service,
            "_is_allowed_notification_day",
            return_value=True,
        ):
            result = service.run(notify=True)

        self.assertEqual(result["alerts_sent"], 0)
        self.assertEqual(result["skipped_schedule"], 1)
        reply_mock.assert_not_called()

    def test_extract_person_name_uses_configured_field_id(self) -> None:
        service = KanbanizeOverdueReturnAlertService()
        person_name = service._extract_person_name(
            {
                "custom_fields": [
                    {"field_id": 551, "display_value": "Kevin Silva de Melo Santos"},
                    {"field_id": 214, "display_value": "Dell Latitude 3420"},
                ]
            },
            551,
        )
        self.assertEqual(person_name, "Kevin Silva de Melo Santos")

    def test_run_skips_outside_allowed_weekday(self) -> None:
        service = KanbanizeOverdueReturnAlertService()
        with mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._resolve_flow",
            return_value={"workflow_id": 213, "source_column_id": 1455, "target_column_id": 1453},
        ), mock.patch(
            "apps.kanbanize.services.KanbanizeArrivalCommandService._listar_cards_coluna",
            return_value={
                "sucesso": True,
                "dados": [
                    {
                        "card_id": 72888,
                        "title": "PRINTI656",
                        "created_at": (
                            timezone.now() - timedelta(days=8)
                        ).isoformat(),
                        "in_current_position_since": (
                            timezone.now() - timedelta(days=8)
                        ).isoformat(),
                    }
                ],
            },
        ), mock.patch(
            "apps.kanbanize.services.KanbanizeAPI.buscar_detalhe_unico",
            return_value={"sucesso": True, "dados": {"custom_fields": []}},
        ), mock.patch.object(
            service,
            "_is_allowed_notification_day",
            return_value=False,
        ):
            result = service.run(notify=False)

        self.assertEqual(result["alerts_sent"], 0)
        self.assertEqual(result["skipped_schedule"], 1)
        state = KanbanizeAlertState.objects.get(card_id=72888)
        self.assertIsNotNone(state.next_notification_at)

    def test_snooze_service_updates_deadline(self) -> None:
        started_at = timezone.make_aware(datetime(2026, 5, 1, 9, 0, 0), timezone.get_current_timezone())
        KanbanizeAlertState.objects.create(
            alert_type=KanbanizeAlertAudit.ALERT_OVERDUE_RETURN,
            board_id=75,
            card_id=72888,
            workflow_id=213,
            column_id=1455,
            card_title="PRINTI656",
            current_position_since=started_at,
            days_in_column=10,
            payload={},
        )

        result = KanbanizeAlertSnoozeService().execute("PRINTI656", "09/05/2026")

        self.assertTrue(result.success)
        state = KanbanizeAlertState.objects.get(card_id=72888)
        self.assertIsNotNone(state.snoozed_until)
