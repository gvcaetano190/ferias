from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.test.utils import override_settings
from django.urls import reverse

from apps.lang.models import (
    LangConversationLog,
    LangExecutionRun,
    LangExecutionStep,
    LangInboundMessage,
    LangKnowledgeChunk,
    LangMemory,
    LangSessionState,
    LangToolAudit,
)
from apps.lang.services import LangService
from apps.lang.studio_runtime import LangStudioRuntimeService
from apps.lang.tool_registry import ToolRegistry
from apps.lang.tools.vacations import ListarSaidasFeriasTool


class LangCapabilitiesTests(SimpleTestCase):
    def test_listar_capacidades_uses_registry_metadata(self) -> None:
        registry = ToolRegistry()

        result = registry.run(
            "listar_capacidades",
            {},
            context=mock.Mock(),
        )

        self.assertTrue(result["success"])
        groups = {item["name"]: item for item in result["capabilities"]}
        self.assertIn("Colaboradores", groups)
        self.assertIn("Ferias", groups)
        self.assertIn("Operacao", groups)
        self.assertIn("Conhecimento", groups)
        self.assertIn("status TOTVS da Maria", groups["Colaboradores"]["examples"])
        self.assertIn("quem sai de ferias hoje?", groups["Ferias"]["examples"])
        self.assertGreaterEqual(result["tool_count"], 10)
        self.assertIn("sincronizar_planilha", result["confirmation_tools"])
        self.assertGreater(groups["Operacao"]["requires_confirmation_count"], 0)

    def test_format_capabilities_answer_mentions_confirmations(self) -> None:
        service = LangService()

        text = service._format_capabilities_answer(
            {
                "capabilities": [
                    {
                        "name": "Operacao",
                        "tools": ["sincronizar_planilha", "consultar_logs_block"],
                        "examples": ["sincronizar", "erros do block"],
                        "requires_confirmation_count": 1,
                    }
                ],
                "tool_count": 2,
                "confirmation_tools": ["sincronizar_planilha"],
            }
        )

        self.assertIn("2 capacidades", text)
        self.assertIn("Operacao [2] (1 acao(oes) com confirmacao):", text)
        self.assertIn("Acoes sensiveis pedem confirmacao antes de executar.", text)


class LangVacationFilterTests(SimpleTestCase):
    @mock.patch("apps.lang.tools.vacations.Ferias.objects")
    def test_listar_saidas_ferias_applies_month_department_and_manager_filters(self, objects_mock) -> None:
        queryset = objects_mock.select_related.return_value.order_by.return_value
        queryset.filter.return_value = queryset
        queryset.__iter__ = mock.Mock(return_value=iter([]))

        tool = ListarSaidasFeriasTool()
        result = tool.run(
            {"query": "quem sai em maio do departamento controladoria do gestor carlos"},
            context=mock.Mock(),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["month"], 5)
        filter_calls = queryset.filter.call_args_list
        self.assertEqual(filter_calls[0].kwargs, {"data_saida__month": 5, "data_saida__year": result["year"]})
        self.assertEqual(filter_calls[1].kwargs, {"colaborador__departamento__icontains": "controladoria"})
        self.assertEqual(filter_calls[2].kwargs, {"colaborador__gestor__icontains": "carlos"})

    @mock.patch("apps.lang.tools.vacations.Ferias.objects")
    def test_listar_saidas_ferias_prefers_explicit_arguments_for_filters(self, objects_mock) -> None:
        queryset = objects_mock.select_related.return_value.order_by.return_value
        queryset.filter.return_value = queryset
        queryset.__iter__ = mock.Mock(return_value=iter([]))

        tool = ListarSaidasFeriasTool()
        result = tool.run(
            {
                "query": "quem sai hoje",
                "department": "financeiro",
                "manager": "maria",
            },
            context=mock.Mock(),
        )

        self.assertTrue(result["success"])
        filter_calls = queryset.filter.call_args_list
        self.assertEqual(filter_calls[1].kwargs, {"colaborador__departamento__icontains": "financeiro"})
        self.assertEqual(filter_calls[2].kwargs, {"colaborador__gestor__icontains": "maria"})

    @mock.patch("apps.lang.tools.vacations.Ferias.objects")
    def test_listar_saidas_ferias_supports_date_range_with_department_and_manager(self, objects_mock) -> None:
        queryset = objects_mock.select_related.return_value.order_by.return_value
        queryset.filter.return_value = queryset
        queryset.__iter__ = mock.Mock(return_value=iter([]))

        tool = ListarSaidasFeriasTool()
        result = tool.run(
            {
                "query": "quem sai de ferias entre 10/05 e 15/05 da area controladoria da gestora maria"
            },
            context=mock.Mock(),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["mode"], "range")
        filter_calls = queryset.filter.call_args_list
        self.assertEqual(
            filter_calls[0].kwargs,
            {"data_saida__gte": result["date_from"], "data_saida__lte": result["date_to"]},
        )
        self.assertEqual(filter_calls[1].kwargs, {"colaborador__departamento__icontains": "controladoria"})
        self.assertEqual(filter_calls[2].kwargs, {"colaborador__gestor__icontains": "maria"})


class LangActionConfirmationTests(TestCase):
    def test_resume_pending_action_confirmation_executes_tool_with_confirmed_flag(self) -> None:
        service = LangService()
        service.tool_registry = mock.Mock()
        service.tool_registry.run.return_value = {
            "tool": "sincronizar_planilha",
            "success": True,
            "result": {"status": "success", "total": 10},
        }

        service._store_pending_action_confirmation(
            user_key="user-1",
            session_key="session-1",
            tool_name="sincronizar_planilha",
            original_text="sincronizar",
            arguments={"query": "sincronizar"},
        )

        result = service._resume_pending_confirmation(
            text="confirmar",
            user_key="user-1",
            session_key="session-1",
        )

        self.assertIsNotNone(result)
        self.assertIn("Acao executada com sucesso.", result["text"])
        service.tool_registry.run.assert_called_once()
        called_arguments = service.tool_registry.run.call_args.args[1]
        self.assertTrue(called_arguments["confirmed"])
        self.assertEqual(called_arguments["query"], "sincronizar")


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)
class LangStudioViewTests(TestCase):
    def test_studio_requires_login(self) -> None:
        response = self.client.get("/lang/studio/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_studio_renders_operational_context(self) -> None:
        user = get_user_model().objects.create_user(
            username="studio-user",
            password="secret123",
        )
        self.client.force_login(user)

        LangConversationLog.objects.create(
            user_key="user-1",
            session_key="group-1",
            input_text="quem sai de ferias hoje?",
            tool_calls_json=[{"tool": "listar_saidas_ferias"}],
            final_answer="Hoje 2 pessoas saem de ferias.",
        )
        LangSessionState.objects.create(
            user_key="user-1",
            session_key="group-1",
            pending_tool="alterar_status_totvs",
            prompt_text="Deseja bloquear o usuario no TOTVS?",
            is_active=True,
        )
        LangMemory.objects.create(
            user_key="user-1",
            session_key="group-1",
            memory_type=LangMemory.TYPE_PROCEDURAL,
            category="project",
            content="O Lang e o orquestrador principal.",
        )
        LangKnowledgeChunk.objects.create(
            source="docs/arq.md",
            title="Arquitetura",
            text="Conteudo",
            source_type="docs",
            checksum="abc123checksumlangstudio",
        )

        response = self.client.get("/lang/studio/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Agent Control Studio")
        self.assertContains(response, "Confirmações pendentes")
        self.assertContains(response, "listar_saidas_ferias")


class LangStudioRuntimeServiceTests(TestCase):
    def test_runtime_service_tracks_message_run_step_and_audit(self) -> None:
        runtime = LangStudioRuntimeService()

        message = runtime.enqueue_message(
            text="bloqueia maria no totvs",
            user_key="user-1",
            session_key="group-1",
            channel="whatsapp",
            external_message_id="msg-1",
        )
        run = runtime.start_run(message=message, model_name="local-model")
        step = runtime.start_step(run=run, step_name="route_with_model", step_order=1)
        runtime.finish_step(step=step, payload={"route": "tool"})
        runtime.record_tool_audit(
            user_key="user-1",
            session_key="group-1",
            tool_name="alterar_status_totvs",
            input_text="bloqueia maria no totvs",
            requires_confirmation=True,
            confirmed=False,
            arguments={"action": "bloquear"},
            result={"message": "Confirme a operação"},
            message=message,
            run=run,
        )
        runtime.complete_run(
            run=run,
            route_name="tool",
            tool_name="alterar_status_totvs",
            response_text="Confirme a operação",
            waiting_confirmation=True,
        )

        message.refresh_from_db()
        run.refresh_from_db()
        step.refresh_from_db()

        self.assertEqual(message.status, LangInboundMessage.STATUS_WAITING_CONFIRMATION)
        self.assertEqual(run.status, LangExecutionRun.STATUS_WAITING_CONFIRMATION)
        self.assertEqual(step.status, LangExecutionStep.STATUS_COMPLETED)
        self.assertEqual(LangToolAudit.objects.count(), 1)


class BotWebhookRoutingTests(TestCase):
    def _payload(self, *, remote_jid: str, text: str, participant: str = "", from_me: bool = False) -> dict:
        return {
            "event": "messages.upsert",
            "data": {
                "key": {
                    "remoteJid": remote_jid,
                    "participant": participant,
                    "fromMe": from_me,
                    "id": "msg-1",
                },
                "message": {
                    "conversation": text,
                },
            },
        }

    @override_settings(
        BOT_ALLOWED_GROUP="120363387414003541@g.us",
        LANG_WHATSAPP_ENABLED=True,
    )
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService.handle")
    def test_webhook_routes_allowed_group_to_lang(self, lang_handle_mock) -> None:
        response = self.client.post(
            reverse("bot:webhook"),
            data=self._payload(
                remote_jid="120363387414003541@g.us",
                participant="5511999999999@s.whatsapp.net",
                text="quem sai de ferias hoje",
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        lang_handle_mock.assert_called_once()
        kwargs = lang_handle_mock.call_args.kwargs
        self.assertEqual(kwargs["reply_to"], "120363387414003541@g.us")
        self.assertEqual(kwargs["session_key"], "120363387414003541@g.us")
        self.assertEqual(kwargs["user_key"], "5511999999999@s.whatsapp.net")

    @override_settings(
        BOT_ALLOWED_GROUP="120363387414003541@g.us",
        LANG_WHATSAPP_ENABLED=False,
    )
    @mock.patch("apps.bot.services.BotService.handle")
    def test_webhook_keeps_legacy_bot_when_lang_flag_is_disabled(self, bot_handle_mock) -> None:
        response = self.client.post(
            reverse("bot:webhook"),
            data=self._payload(
                remote_jid="120363387414003541@g.us",
                text="oi",
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        bot_handle_mock.assert_called_once()
