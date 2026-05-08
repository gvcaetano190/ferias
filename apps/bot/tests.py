from __future__ import annotations

from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from apps.bot.services import BotService, _format_schedule_datetime


class ScheduleFormattingTests(SimpleTestCase):
    def test_format_schedule_datetime_converts_utc_to_local_timezone(self) -> None:
        value = datetime(2026, 4, 29, 8, 0, tzinfo=dt_timezone.utc)

        formatted = _format_schedule_datetime(value)

        self.assertEqual(formatted, "29/04/2026 as 05:00")

    def test_format_schedule_datetime_handles_empty_values(self) -> None:
        self.assertEqual(_format_schedule_datetime(None), "-")


class BotTaskNotificationTests(SimpleTestCase):
    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.block.tasks.run_operational_verification")
    def test_operational_verification_from_bot_disables_task_notification(
        self,
        run_mock,
        reply_mock,
    ) -> None:
        run_mock.return_value = {"status": "success", "run_id": 1}

        BotService()._reply_verificacao_operacional("destino")

        run_mock.assert_called_once_with(notify=False)
        self.assertGreaterEqual(reply_mock.call_count, 2)

    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.sync.tasks.run_spreadsheet_sync")
    def test_spreadsheet_sync_from_bot_disables_task_notification(
        self,
        run_mock,
        reply_mock,
    ) -> None:
        run_mock.return_value = {"status": "success", "total": 10}

        BotService()._reply_sincronizar("destino")

        run_mock.assert_called_once_with(notify=False)
        self.assertGreaterEqual(reply_mock.call_count, 2)

    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.block.tasks.run_block_verification")
    def test_block_execution_from_bot_uses_operational_queue_and_disables_task_notification(
        self,
        run_mock,
        reply_mock,
    ) -> None:
        run_mock.return_value = {
            "bloqueios_feitos": 1,
            "desbloqueios_feitos": 0,
            "sincronizados": 0,
            "ignorados": 0,
            "erros": 0,
            "used_operational_queue": True,
        }

        BotService()._reply_executar_block("destino")

        run_mock.assert_called_once_with(
            notify=False,
            require_operational_queue=True,
        )
        self.assertGreaterEqual(reply_mock.call_count, 2)


class BotCommandParsingTests(SimpleTestCase):
    def test_parse_command_identifies_block_execution_aliases(self) -> None:
        service = BotService()

        self.assertEqual(service._parse_command("executar block"), "executar_block")
        self.assertEqual(service._parse_command("desblok"), "executar_block")

    def test_parse_command_identifies_totvs_lookup(self) -> None:
        service = BotService()

        self.assertEqual(service._parse_command("totvs gabriel"), "consultar_totvs")
        self.assertEqual(service._parse_command("totvs bloquear gabriel"), "bloquear_totvs")
        self.assertEqual(service._parse_command("totvs desbloquar gabriel"), "desbloquear_totvs")

    def test_parse_command_identifies_latest_sync(self) -> None:
        service = BotService()

        self.assertEqual(service._parse_command("ultima sincronizacao"), "ultima_sincronizacao")

    def test_parse_command_identifies_forecast_aliases(self) -> None:
        service = BotService()

        self.assertEqual(service._parse_command("previsao hoje"), "previsao")
        self.assertEqual(service._parse_command("previsao amanha"), "previsao")
        self.assertEqual(service._parse_command("previsao maio"), "previsao")

    def test_parse_command_identifies_kanbanize_arrival(self) -> None:
        service = BotService()

        self.assertEqual(service._parse_command("chegou printi715"), "kanbanize_chegou")

    def test_parse_command_identifies_kanbanize_deadline(self) -> None:
        service = BotService()

        self.assertEqual(service._parse_command("prazo printi715 09/05"), "kanbanize_prazo")

    def test_parse_command_identifies_docusign_term_lookup(self) -> None:
        service = BotService()

        self.assertEqual(service._parse_command("printi823"), "docusign_busca")


class BotTotvsReplyTests(SimpleTestCase):
    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.bot.queries.BotQueryService.localizar_colaborador")
    @mock.patch("apps.totvs.services.TotvsIntegrationService")
    def test_reply_consultar_totvs_by_login(
        self,
        totvs_service_cls,
        localizar_mock,
        reply_mock,
    ) -> None:
        colaborador = mock.Mock(
            nome="Gabriel Vinicius Caetano",
            email="gabriel.caetano@printi.com.br",
            login_ad="gabriel.caetano",
        )
        localizar_mock.return_value = colaborador
        totvs_service = totvs_service_cls.return_value
        totvs_service.consultar_usuario.return_value = mock.Mock(active=False)

        BotService()._reply_consultar_totvs("destino", "gabriel")

        totvs_service.consultar_usuario.assert_called_once_with("gabriel.caetano")
        reply_mock.assert_called_once()
        mensagem = reply_mock.call_args.args[1]
        self.assertIn("Totvs - Gabriel Vinicius Caetano", mensagem)
        self.assertIn("Gabriel Vinicius Caetano", mensagem)
        self.assertIn("STATUS: BLOQUEADO", mensagem)

    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.bot.queries.BotQueryService.localizar_colaborador")
    @mock.patch("apps.totvs.services.TotvsIntegrationService")
    def test_reply_bloquear_totvs(
        self,
        totvs_service_cls,
        localizar_mock,
        reply_mock,
    ) -> None:
        colaborador = mock.Mock(
            nome="Gabriel Vinicius Caetano",
            email="gabriel.caetano@printi.com.br",
            login_ad="gabriel.caetano",
        )
        localizar_mock.return_value = colaborador
        totvs_service = totvs_service_cls.return_value
        totvs_service.atualizar_status_usuario.return_value = mock.Mock(active=False)

        BotService()._reply_alterar_totvs("destino", "gabriel", active=False)

        totvs_service.atualizar_status_usuario.assert_called_once_with(
            identifier="gabriel.caetano",
            active=False,
        )
        mensagem = reply_mock.call_args.args[1]
        self.assertIn("Totvs - Gabriel Vinicius Caetano", mensagem)
        self.assertIn("STATUS: BLOQUEADO", mensagem)

    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.bot.queries.BotQueryService.localizar_colaborador")
    @mock.patch("apps.totvs.services.TotvsIntegrationService")
    def test_reply_desbloquear_totvs(
        self,
        totvs_service_cls,
        localizar_mock,
        reply_mock,
    ) -> None:
        colaborador = mock.Mock(
            nome="Gabriel Vinicius Caetano",
            email="gabriel.caetano@printi.com.br",
            login_ad="gabriel.caetano",
        )
        localizar_mock.return_value = colaborador
        totvs_service = totvs_service_cls.return_value
        totvs_service.atualizar_status_usuario.return_value = mock.Mock(active=True)

        BotService()._reply_alterar_totvs("destino", "gabriel", active=True)

        totvs_service.atualizar_status_usuario.assert_called_once_with(
            identifier="gabriel.caetano",
            active=True,
        )
        mensagem = reply_mock.call_args.args[1]
        self.assertIn("Totvs - Gabriel Vinicius Caetano", mensagem)
        self.assertIn("STATUS: DESBLOQUEADO", mensagem)


class BotKanbanizeReplyTests(SimpleTestCase):
    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.kanbanize.services.KanbanizeArrivalCommandService.execute")
    def test_reply_kanbanize_chegou_returns_service_message(
        self,
        execute_mock,
        reply_mock,
    ) -> None:
        from apps.kanbanize.services import KanbanizeCommandResult

        execute_mock.return_value = KanbanizeCommandResult(
            success=True,
            message="Maquina PRINTI715 movida para Done.\n@5511971001919 favor fazer o checklist de devolucao.",
            mentioned=["5511971001919"],
        )

        BotService()._reply_kanbanize_chegou("destino", "PRINTI715")

        execute_mock.assert_called_once_with("PRINTI715")
        reply_mock.assert_called_once_with(
            "destino",
            "Maquina PRINTI715 movida para Done.\n@5511971001919 favor fazer o checklist de devolucao.",
            mentioned=["5511971001919"],
        )

    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.kanbanize.services.KanbanizeAlertSnoozeService.execute")
    def test_reply_kanbanize_prazo_returns_service_message(
        self,
        execute_mock,
        reply_mock,
    ) -> None:
        from apps.kanbanize.services import KanbanizeCommandResult

        execute_mock.return_value = KanbanizeCommandResult(
            success=True,
            message="Prazo registrado para PRINTI715 ate 09/05/2026.",
        )

        BotService()._reply_kanbanize_prazo("destino", "PRINTI715 09/05")

        execute_mock.assert_called_once_with("PRINTI715", "09/05")
        reply_mock.assert_called_once_with(
            "destino",
            "Prazo registrado para PRINTI715 ate 09/05/2026.",
        )


class BotBuscarColaboradorNinjaTests(SimpleTestCase):
    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.bot.services._format_ninja_devices")
    @mock.patch("apps.bot.queries.BotQueryService.buscar_colaborador")
    def test_reply_buscar_colaborador_includes_ninja_section(
        self,
        buscar_mock,
        ninja_mock,
        reply_mock,
    ) -> None:
        buscar_mock.return_value = {
            "nome": "Ana Luisa",
            "email": "ana@printi.com.br",
            "login_ad": "ana.calderano",
            "departamento": "Grandes Contas",
            "gestor": "Luiz Fernando",
            "ferias_saida": None,
            "ferias_retorno": None,
            "status_vpn": "-",
            "status_ad": "-",
        }
        ninja_mock.return_value = "\n\nNinja:\nNOTE123 (Windows)\nTermo: Sem termo cadastrado"

        BotService()._reply_buscar_colaborador("destino", "ana")

        reply_mock.assert_called_once()
        mensagem = reply_mock.call_args.args[1]
        self.assertIn("Ana Luisa", mensagem)
        self.assertIn("Ninja:", mensagem)
        self.assertIn("NOTE123 (Windows)", mensagem)

    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.bot.services._format_ninja_devices")
    @mock.patch("apps.bot.queries.BotQueryService.buscar_colaborador")
    def test_reply_buscar_colaborador_keeps_base_message_when_ninja_is_empty(
        self,
        buscar_mock,
        ninja_mock,
        reply_mock,
    ) -> None:
        buscar_mock.return_value = {
            "nome": "Ana Luisa",
            "email": "ana@printi.com.br",
            "login_ad": "ana.calderano",
            "departamento": "Grandes Contas",
            "gestor": "Luiz Fernando",
            "ferias_saida": None,
            "ferias_retorno": None,
            "status_vpn": "-",
            "status_ad": "-",
        }
        ninja_mock.return_value = ""

        BotService()._reply_buscar_colaborador("destino", "ana")

        reply_mock.assert_called_once()
        mensagem = reply_mock.call_args.args[1]
        self.assertIn("Ana Luisa", mensagem)
        self.assertIn("AD:", mensagem)
        self.assertNotIn("Ninja:", mensagem)


class BotDocuSignReplyTests(SimpleTestCase):
    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.bot.services.BotService._reply_file")
    @mock.patch("apps.docusign.services.DocuSignService.process_term")
    def test_reply_docusign_sends_pdf_when_document_is_completed(
        self,
        process_mock,
        reply_file_mock,
        reply_text_mock,
    ) -> None:
        from apps.docusign.services import DocuSignSearchResult

        with mock.patch("pathlib.Path.exists", return_value=True), mock.patch(
            "pathlib.Path.read_bytes",
            return_value=b"%PDF-1.4",
        ):
            process_mock.return_value = DocuSignSearchResult(
                term="PRINTI823",
                status="completed",
                message="Sucesso! O arquivo foi salvo.",
                downloaded_file="PRINTI823_documento_concluido.pdf",
                downloaded_path=Path("C:/tmp/PRINTI823_documento_concluido.pdf"),
            )

            BotService()._reply_docusign("destino", "PRINTI823")

        reply_text_mock.assert_not_called()
        reply_file_mock.assert_called_once()

    @mock.patch("apps.bot.services.BotService._reply_text")
    @mock.patch("apps.docusign.services.DocuSignService.process_term")
    def test_reply_docusign_only_sends_text_when_document_is_pending(
        self,
        process_mock,
        reply_text_mock,
    ) -> None:
        from apps.docusign.services import DocuSignSearchResult

        process_mock.return_value = DocuSignSearchResult(
            term="PRINTI823",
            status="pending",
            message="O documento esta pendente.",
        )

        BotService()._reply_docusign("destino", "PRINTI823")

        reply_text_mock.assert_called_once_with("destino", "O documento esta pendente.")
