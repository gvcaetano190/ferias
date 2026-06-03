from __future__ import annotations

import asyncio
from datetime import date, timedelta
from unittest import mock
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.block.tests.helpers import BlockIntegrationDataMixin
from apps.lang.circuit_breaker import CircuitBreakerException, CircuitBreakerService
from apps.lang.document_ingestion import DocumentIngestionService
from apps.lang.models import (
    LangConversationLog,
    LangDatabaseChangeAudit,
    LangExecutionRun,
    LangExecutionStep,
    LangInboundMessage,
    LangKnowledgeDocument,
    LangKnowledgeChunk,
    LangMemory,
    LangSessionState,
    LangToolAudit,
)
from apps.lang.queue_maintenance import clear_whatsapp_runtime_queue
from apps.lang.graph.nodes import decide_after_routing
from apps.lang.graph.nodes import route_with_model_node
from apps.lang.graph.service import LangGraphService
from apps.lang.routing.model import ModelRouteDecision, ModelRouter
from apps.lang.routing.router import IntentRouter
from apps.lang.routing.intent import RouteDecision
from apps.lang.retry_policy import LangRetryPolicy
from apps.lang.routing_policy import confidence_band, should_use_model_router
from apps.lang.tool_health_service import ToolHealthException, ToolHealthService
from apps.lang.tool_policy import ToolPolicyException, ToolPolicyService
from apps.lang.tools.base import ToolContext, _resolve_collaborator
from apps.lang.tools.db_management import AlterarColaboradorTool, CriarColaboradorTool
from apps.lang.tools.documents import DOCUMENT_TOOLS_BASE_DIR, GerarTermoComodatoTool
from apps.lang.tools.operations import (
    ConsultarDocuSignTermoTool,
    ConsultarEntregaEnvioKanbanizeTool,
    ConsultarStatusEntregaEnvioDocuSignTool,
)
from apps.lang.whatsapp_cache_policy import WhatsappCachePolicy
from apps.lang.whatsapp_service import LangWhatsappService
from apps.lang.services import LangService
from apps.lang.studio_runtime import LangStudioRuntimeService
from apps.lang.studio_service import LangStudioService
from apps.lang.tool_registry import ToolRegistry
from apps.lang.response_artifacts import LangResponseArtifact
from apps.lang.responders import format_documento_answer
from apps.lang.responders import format_resumo_ferias_answer
from apps.lang.tools.vacations import ConsultarFeriasColaboradorTool, ListarRetornosFeriasTool, ListarSaidasFeriasTool
from apps.people.models import Colaborador, Ferias
from integrations.lmstudio.client import LMStudioClient
from integrations.document_word_tools import executar_tool_documento
from integrations.document_word_tools.config import DocumentToolSettings


class LangCapabilitiesTests(SimpleTestCase):
    def test_intent_router_treats_greeting_as_chat_not_capabilities(self) -> None:
        decision = IntentRouter().decide("ola")

        self.assertEqual(decision.route, "chat")
        self.assertFalse(decision.should_use_tool)

    def test_intent_router_routes_explicit_capabilities_request(self) -> None:
        decision = IntentRouter().decide("o que posso fazer dentro do sistema")

        self.assertEqual(decision.route, "capabilities")
        self.assertTrue(decision.should_use_tool)
        self.assertEqual(decision.tool_name, "listar_capacidades")


class LangArchitectureBoundaryTests(SimpleTestCase):
    def test_internal_modules_do_not_import_legacy_lang_roots(self) -> None:
        legacy_modules = {
            "intent_router",
            "knowledge_base",
            "memory_agent",
            "memory_extractor",
            "memory_policy",
            "memory_service",
            "model_router",
            "rag_agent",
            "langgraph_app",
            "langgraph_nodes",
            "langgraph_service",
            "langgraph_state",
        }
        allowed_wrapper_files = {
            "intent_router.py",
            "knowledge_base.py",
            "memory_agent.py",
            "memory_extractor.py",
            "memory_policy.py",
            "memory_service.py",
            "model_router.py",
            "rag_agent.py",
            "langgraph_app.py",
            "langgraph_nodes.py",
            "langgraph_service.py",
            "langgraph_state.py",
        }
        root_dir = Path(__file__).resolve().parent
        violations: list[str] = []

        for path in root_dir.rglob("*.py"):
            if "migrations" in path.parts or path.name in allowed_wrapper_files:
                continue
            text = path.read_text(encoding="utf-8")
            for module_name in legacy_modules:
                if f"from apps.lang.{module_name} import" in text or f"import apps.lang.{module_name}" in text:
                    violations.append(str(path.relative_to(root_dir)))

        self.assertEqual(
            [],
            violations,
            f"Modulos internos do apps.lang nao devem importar a raiz legada: {violations}",
        )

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
        self.assertIn("Documentos", groups)
        self.assertIn("status TOTVS da Maria", groups["Colaboradores"]["examples"])
        self.assertIn("quem sai de ferias hoje?", groups["Ferias"]["examples"])
        self.assertIn("gere um termo de comodato para Gabriel com notebook Dell G15 PRINTI123 ST1213GG", groups["Documentos"]["examples"])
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

    def test_whatsapp_service_classifies_greeting_and_capabilities_fast_paths(self) -> None:
        service = LangWhatsappService()

        self.assertTrue(service._is_greeting_message("Olá"))
        self.assertFalse(service._is_capabilities_fast_path_message("Olá"))
        self.assertTrue(service._is_capabilities_fast_path_message("o que posso fazer"))


class LangRoutingPolicyTests(SimpleTestCase):
    def test_routing_policy_skips_model_router_for_high_confidence(self) -> None:
        decision = IntentRouter().decide("quem sai de ferias hoje")

        self.assertEqual(confidence_band(decision.confidence), "high")
        self.assertFalse(should_use_model_router(decision, use_model_router=True))

    def test_routing_policy_uses_model_router_for_low_confidence(self) -> None:
        decision = IntentRouter().decide("gabriel")

        self.assertEqual(confidence_band(decision.confidence), "low")
        self.assertTrue(should_use_model_router(decision, use_model_router=True))

    def test_routing_policy_can_force_model_router(self) -> None:
        decision = IntentRouter().decide("o que eu posso fazer dentro do meu sistema")

        self.assertTrue(
            should_use_model_router(
                decision,
                use_model_router=True,
                force_model_router=True,
            )
        )

    def test_intent_router_routes_comodato_request_to_document_tool(self) -> None:
        decision = IntentRouter().decide(
            "gere o termo de comodato do Gabriel para Notebook Dell G15 PRINTI123 ST1213GG"
        )

        self.assertEqual(decision.route, "tool")
        self.assertTrue(decision.should_use_tool)
        self.assertEqual(decision.tool_name, "gerar_termo_comodato")

    def test_langgraph_completed_after_routing_finishes_graph(self) -> None:
        self.assertEqual(decide_after_routing({"route": "completed"}), "done")

    @mock.patch("apps.lang.graph.nodes._service")
    def test_langgraph_uses_model_router_direct_answer_without_second_chat(self, service_mock) -> None:
        service = mock.Mock()
        decision = RouteDecision(route="chat", should_use_tool=False, reason="Chat comum.", confidence=0.5)
        service.intent_router.decide.return_value = decision
        service.tool_registry.list_tools.return_value = []
        service.model_router.decide.return_value = ModelRouteDecision(
            route="chat",
            should_use_tool=False,
            tool_name="",
            tool_arguments={},
            final_answer="Para criar um termo, envie nome, maquina, ST e acessorios.",
            reason="Usuario perguntou como pedir um termo.",
            raw_response='{"route":"chat"}',
            usage={"completion_tokens": 20},
            elapsed_seconds=1.2,
        )
        service._validate_and_adjust_decision.side_effect = lambda _text, item: item
        service._build_direct_answer_result.return_value = {
            "text": "Para criar um termo, envie nome, maquina, ST e acessorios.",
            "usage": {},
            "elapsed_seconds": None,
            "tool_calls": [],
        }
        service_mock.return_value = service

        result = route_with_model_node(
            {
                "user_input": "o que eu preciso mandar para criar um termo?",
                "use_model_router": True,
                "force_model_router": True,
            }
        )

        self.assertEqual(result["route"], "completed")
        self.assertEqual(result["final_answer"], "Para criar um termo, envie nome, maquina, ST e acessorios.")

    @mock.patch("apps.lang.graph.nodes._service")
    def test_langgraph_faz_fallback_para_regra_local_se_model_router_falhar(self, service_mock) -> None:
        service = mock.Mock()
        decision = RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="gerar_termo_comodato",
            tool_arguments={"query": "crie o termo para debora, maquina printi123, st: st123"},
            reason="Pedido para gerar termo.",
            confidence=0.94,
        )
        service.intent_router.decide.return_value = decision
        service.tool_registry.list_tools.return_value = [{"name": "gerar_termo_comodato", "description": "Gera termo."}]
        service.model_router.decide.side_effect = ValueError("Expecting value: line 1 column 1 (char 0)")
        service._validate_and_adjust_decision.side_effect = lambda _text, item: item
        service_mock.return_value = service

        result = route_with_model_node(
            {
                "user_input": "Crie o termo para Debora, maquina PRINTI123, ST: ST123",
                "use_model_router": True,
                "force_model_router": True,
            }
        )

        self.assertEqual(result["route"], "tool")
        self.assertEqual(result["tool_name"], "gerar_termo_comodato")
        self.assertIn("fallback", result["route_reason"])


class DocumentToolsTests(SimpleTestCase):
    def test_gerar_termo_comodato_tool_parses_query(self) -> None:
        tool = GerarTermoComodatoTool()

        payload = tool._build_payload(
            {
                "query": "gere o termo de comodato do Gabriel Vinicius Caetano para Notebook Dell G15 PRINTI123 ST1213GG com Carregador",
            }
        )

        self.assertEqual(payload["nome_colaborador"], "Gabriel Vinicius Caetano")
        self.assertEqual(
            payload["ativos"],
            [
                {
                    "modelo": "Notebook Dell G15",
                    "hostname": "PRINTI123",
                    "st": "ST1213GG",
                    "acessorios": "Carregador",
                }
            ],
        )

    def test_document_templates_are_packaged_with_project(self) -> None:
        self.assertTrue((DOCUMENT_TOOLS_BASE_DIR / "templates_pdf" / "comodato_equipamentos_modelo.pdf").exists())

    def test_format_documento_answer_para_whatsapp_fica_curto(self) -> None:
        text = format_documento_answer(
            {
                "tool": "gerar_termo_comodato",
                "success": True,
                "arquivo_saida": "/Users/gabriel.caetano/Documents/ferias/integrations/document_word_tools/saida/Comodato de Equipamentos - Gabriel Vinicius Caetano - PRINTI123.pdf",
                "valido": True,
            }
        )

        self.assertEqual(
            text,
            "Termo Gabriel Vinicius Caetano\n\nComodato de Equipamentos - Gabriel Vinicius Caetano - PRINTI123.pdf",
        )

    def test_response_artifact_detecta_pdf_de_arquivo_saida(self) -> None:
        artifact = LangResponseArtifact.from_dict(
            {
                "text": "Termo Gabriel Vinicius Caetano\n\nComodato de Equipamentos - Gabriel Vinicius Caetano - PRINTI123.pdf",
                "tool_calls": [
                    {
                        "tool": "gerar_termo_comodato",
                        "arquivo_saida": "/Users/gabriel.caetano/Documents/ferias/integrations/document_word_tools/saida/Comodato de Equipamentos - Gabriel Vinicius Caetano - PRINTI123.pdf",
                    }
                ],
            }
        )

        self.assertEqual(
            artifact.media_path,
            "/Users/gabriel.caetano/Documents/ferias/integrations/document_word_tools/saida/Comodato de Equipamentos - Gabriel Vinicius Caetano - PRINTI123.pdf",
        )
        self.assertEqual(artifact.media_type, "document")

    def test_tool_registry_expoe_tools_genericas_de_documento(self) -> None:
        registry = ToolRegistry()
        names = {item["name"] for item in registry.list_tools()}
        self.assertIn("ler_documento", names)
        self.assertIn("escrever_documento", names)
        self.assertIn("criar_documento", names)

    def test_gerar_termo_comodato_aceita_monitor_sem_hostname(self) -> None:
        result = executar_tool_documento(
            "gerar_termo_comodato",
            {
                "nome_colaborador": "Débora Silva Lima",
                "ativos": [
                    {
                        "modelo": "Maquina",
                        "hostname": "PRINTI345",
                        "st": "ST5739GH",
                        "acessorios": "Kit Mouse e Teclado",
                    },
                    {
                        "modelo": "Monitor Dell SE2216H",
                        "hostname": "",
                        "st": "GJGI88878",
                    },
                ],
            },
            settings=DocumentToolSettings(base_dir=DOCUMENT_TOOLS_BASE_DIR),
        )

        self.assertTrue(result["valido"])
        self.assertIn("Ativo: Maquina - PRINTI345 - Service Tag: ST5739GH + Kit Mouse e Teclado", result["bloco_ativos"])
        self.assertIn("Ativo: Monitor Dell SE2216H - Service Tag: GJGI88878", result["bloco_ativos"])

    def test_gerar_termo_comodato_parseia_frase_livre_com_monitor_e_acessorio(self) -> None:
        payload = GerarTermoComodatoTool()._build_payload(
            {
                "query": (
                    "Crie o termo para a Débora Silva Lima, máquina PRINTI345, ST: ST5739GH, "
                    "MONITOR DELL SE2216H, ST: GJGI88878 mais kit mouse e teclado"
                )
            }
        )

        self.assertEqual(payload["nome_colaborador"], "Débora Silva Lima")
        self.assertEqual(
            payload["ativos"],
            [
                {
                    "modelo": "Maquina",
                    "hostname": "PRINTI345",
                    "st": "ST5739GH",
                    "acessorios": "Monitor Dell SE2216H - Service Tag: GJGI88878 + Kit Mouse e Teclado",
                },
            ],
        )

    def test_gerar_termo_comodato_aceita_ativo_texto_unico_da_llm(self) -> None:
        payload = GerarTermoComodatoTool()._build_payload(
            {
                "nome_colaborador": "Débora Silva Lima",
                "ativo_texto": (
                    "Notebook Dell - PRINTI345 - Service Tag: ST5739GH + "
                    "Monitor Dell Se2216h - Service Tag: GJGI88878 + Kit Mouse e Teclado"
                ),
            }
        )

        self.assertEqual(payload["nome_colaborador"], "Débora Silva Lima")
        self.assertEqual(
            payload["ativos"],
            [
                {
                    "modelo": "Notebook Dell",
                    "hostname": "PRINTI345",
                    "st": "ST5739GH",
                    "acessorios": "Monitor Dell Se2216h - Service Tag: GJGI88878 + Kit Mouse e Teclado",
                }
            ],
        )

    def test_intent_router_rota_termo_sem_palavra_comodato(self) -> None:
        decision = IntentRouter().decide(
            "Crie o termo para a Débora Silva Lima, máquina PRINTI345, ST: ST5739GH"
        )

        self.assertEqual(decision.tool_name, "gerar_termo_comodato")

    def test_intent_router_rota_consulta_docusign_por_nome(self) -> None:
        decision = IntentRouter().decide("Gabriel Vinicius tem termo?")

        self.assertEqual(decision.route, "tool")
        self.assertEqual(decision.tool_name, "consultar_docusign_termo")

    def test_consultar_docusign_tool_limpa_pergunta_por_nome(self) -> None:
        tool = ConsultarDocuSignTermoTool()

        self.assertEqual(tool._extract_term("Gabriel Vinicius tem termo?"), "Gabriel Vinicius")

    @mock.patch("apps.docusign.services.DocuSignService.process_term")
    def test_consultar_docusign_tool_runs_service_outside_active_asyncio_loop(self, process_term_mock) -> None:
        process_term_mock.return_value = mock.Mock(
            status="pending",
            term="PRINTI123",
            message="Documento pendente.",
            pending_signers=["Gabriel"],
            downloaded_file="",
            downloaded_path=None,
            needs_auth=False,
            auth_url="",
            auth_session_id="",
        )
        tool = ConsultarDocuSignTermoTool()

        async def run_tool():
            return tool.run({"term": "PRINTI123"}, context=ToolContext())

        result = asyncio.run(run_tool())

        self.assertEqual(result["status"], "pending")
        process_term_mock.assert_called_once_with("PRINTI123")


class LMStudioClientTests(SimpleTestCase):
    class _FakeResponse:
        def __init__(
            self,
            *,
            payload: dict | None = None,
            text: str = "",
            status_code: int = 200,
        ) -> None:
            self._payload = payload or {}
            self.text = text
            self.status_code = status_code

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                exc = requests.HTTPError(self.text)
                exc.response = self
                raise exc

        def json(self) -> dict:
            return self._payload

    @override_settings(LMSTUDIO_ENABLE_THINKING=True, LMSTUDIO_REASONING_EFFORT="medium")
    def test_client_aplica_preferencias_de_reasoning_no_payload(self) -> None:
        client = LMStudioClient()
        payload = {
            "model": "qwen/qwen3.5-9b",
            "messages": [{"role": "user", "content": "teste"}],
            "temperature": 0.0,
        }

        client._apply_reasoning_preferences(payload)

        self.assertEqual(payload["enable_thinking"], True)
        self.assertEqual(payload["chat_template_kwargs"]["enable_thinking"], True)
        self.assertEqual(payload["reasoning"]["effort"], "medium")

    @override_settings(
        LMSTUDIO_BASE_URL="http://127.0.0.1:1234/v1",
        LMSTUDIO_MODEL="qwen/qwen3.5-9b",
        LMSTUDIO_ENABLE_THINKING=True,
        LMSTUDIO_REASONING_EFFORT="medium",
    )
    @mock.patch("integrations.lmstudio.client.requests.post")
    def test_client_carrega_modelo_descarregado_e_repete_chat(self, post_mock) -> None:
        post_mock.side_effect = [
            self._FakeResponse(text='{"error":"Model unloaded."}', status_code=400),
            self._FakeResponse(payload={"loaded": True}),
            self._FakeResponse(
                payload={
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"completion_tokens": 1},
                }
            ),
        ]

        client = LMStudioClient()
        result = client.chat_with_options([{"role": "user", "content": "teste"}], temperature=0.0)

        self.assertEqual(result["choices"][0]["message"]["content"], "ok")
        self.assertEqual(post_mock.call_args_list[0].args[0], "http://127.0.0.1:1234/v1/chat/completions")
        self.assertEqual(post_mock.call_args_list[1].args[0], "http://127.0.0.1:1234/api/v1/models/load")
        self.assertEqual(post_mock.call_args_list[1].kwargs["json"], {"model": "qwen/qwen3.5-9b"})
        self.assertEqual(post_mock.call_args_list[2].args[0], "http://127.0.0.1:1234/v1/chat/completions")

    @override_settings(LMSTUDIO_ENABLE_THINKING=True, LMSTUDIO_REASONING_EFFORT="medium")
    @mock.patch("integrations.lmstudio.client.requests.post")
    def test_chat_with_options_pode_desligar_thinking_por_chamada(self, post_mock) -> None:
        post_mock.return_value = self._FakeResponse(payload={"choices": [{"message": {"content": "ok"}}]})

        LMStudioClient().chat_with_options(
            [{"role": "user", "content": "teste"}],
            enable_thinking=False,
            reasoning_effort="none",
        )

        sent_payload = post_mock.call_args.kwargs["json"]
        self.assertEqual(sent_payload["enable_thinking"], False)
        self.assertEqual(sent_payload["chat_template_kwargs"]["enable_thinking"], False)
        self.assertEqual(sent_payload["reasoning"]["effort"], "none")


class ModelRouterTests(SimpleTestCase):
    def test_model_router_entende_tool_call_nativo(self) -> None:
        client = mock.Mock()
        client.chat_with_options.return_value = {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "gerar_termo_comodato",
                                    "arguments": (
                                        '{"nome_colaborador":"Débora Silva Lima",'
                                        '"ativo_texto":"Notebook Dell - PRINTI345 - Service Tag: ST5739GH + Monitor Dell Se2216h - Service Tag: GJGI88878 + Kit Mouse e Teclado"}'
                                    ),
                                },
                            }
                        ],
                    }
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 20, "total_tokens": 140},
            "_request_elapsed_seconds": 0.8,
        }

        decision = ModelRouter(client=client).decide(
            text="Crie o termo para a Débora Silva Lima...",
            available_tools=[
                {
                    "name": "gerar_termo_comodato",
                    "description": "Gera termo de comodato.",
                }
            ],
        )

        self.assertTrue(decision.should_use_tool)
        self.assertEqual(decision.tool_name, "gerar_termo_comodato")
        self.assertEqual(decision.tool_arguments["nome_colaborador"], "Débora Silva Lima")
        self.assertIn("Monitor Dell", decision.tool_arguments["ativo_texto"])
        call_kwargs = client.chat_with_options.call_args.kwargs
        self.assertEqual(call_kwargs["enable_thinking"], False)
        self.assertEqual(call_kwargs["reasoning_effort"], "none")
        self.assertIn("response_format", call_kwargs)


class WhatsappCachePolicyTests(SimpleTestCase):
    def test_cache_policy_allows_explicit_capabilities_requests(self) -> None:
        policy = WhatsappCachePolicy()

        self.assertTrue(policy.should_read_cache(text="o que posso fazer"))
        self.assertTrue(
            policy.should_store_cache(
                text="o que posso fazer",
                tool_name="listar_capacidades",
                needs_confirmation=False,
                has_media=False,
                is_error=False,
            )
        )

    def test_cache_policy_blocks_operational_queries(self) -> None:
        policy = WhatsappCachePolicy()

        self.assertFalse(policy.should_read_cache(text="quem sai de ferias hoje"))
        self.assertFalse(
            policy.should_store_cache(
                text="quem sai de ferias hoje",
                tool_name="listar_saidas_ferias",
                needs_confirmation=False,
                has_media=False,
                is_error=False,
            )
        )


class LangWhatsappMetricsTests(SimpleTestCase):
    @mock.patch.object(LangWhatsappService, "_get_provider")
    def test_send_result_appends_runtime_metrics(self, provider_mock) -> None:
        provider = mock.Mock()
        provider_mock.return_value = provider
        service = LangWhatsappService()

        service._send_result(
            reply_to="120363387414003541@g.us",
            result={
                "text": "Resposta pronta.",
                "usage": {"completion_tokens": 258},
                "elapsed_seconds": 1.8,
            },
        )

        provider.send_text.assert_called_once_with(
            destination="120363387414003541@g.us",
            text="Resposta pronta.\n\n⏱ 1.8s ⚡ 258 tokens 🚀 143.3 t/s",
        )


class LangWhatsappStoredMetricsTests(TestCase):
    @mock.patch.object(LangWhatsappService, "_start_queue_worker")
    def test_handle_ignores_duplicate_external_message_id(self, worker_mock) -> None:
        service = LangWhatsappService()
        original = LangInboundMessage.objects.create(
            channel="whatsapp",
            external_message_id="same-msg-id",
            user_key="user-1",
            session_key="group-1",
            input_text="Quando o Gabriel saiu de ferias?",
        )

        result = service.handle(
            reply_to="group-1",
            text="Quando o Gabriel saiu de ferias?",
            user_key="user-1",
            session_key="group-1",
            external_message_id="same-msg-id",
        )

        self.assertEqual(result, original)
        self.assertEqual(LangInboundMessage.objects.filter(external_message_id="same-msg-id").count(), 1)
        worker_mock.assert_called_once_with(session_key="group-1")

    def test_process_pending_queue_ignores_duplicate_pending_message(self) -> None:
        service = LangWhatsappService()
        original = LangInboundMessage.objects.create(
            channel="whatsapp",
            external_message_id="same-msg-id",
            user_key="user-1",
            session_key="group-1",
            input_text="Quando o Gabriel saiu de ferias?",
            status=LangInboundMessage.STATUS_WAITING_CONFIRMATION,
        )
        duplicate = LangInboundMessage.objects.create(
            channel="whatsapp",
            external_message_id="same-msg-id",
            user_key="user-1",
            session_key="group-1",
            input_text="Quando o Gabriel saiu de ferias?",
        )

        with mock.patch.object(service, "process_queued_message") as process_mock:
            service.process_pending_queue(session_key="group-1")

        duplicate.refresh_from_db()
        self.assertEqual(duplicate.status, LangInboundMessage.STATUS_IGNORED)
        self.assertIn(str(original.id), duplicate.error_message)
        process_mock.assert_not_called()

    @override_settings(LANG_WHATSAPP_STALE_PROCESSING_SECONDS=60)
    def test_process_pending_queue_recovers_stale_processing_message(self) -> None:
        service = LangWhatsappService()
        message = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-1",
            session_key="stale-session-test",
            input_text="teste",
            status=LangInboundMessage.STATUS_PROCESSING,
            locked_at=timezone.now() - timedelta(minutes=5),
        )

        updated = service._recover_stale_processing_messages(session_key="stale-session-test")

        message.refresh_from_db()
        self.assertEqual(updated, 1)
        self.assertEqual(message.status, LangInboundMessage.STATUS_PENDING)

    @mock.patch.object(LangWhatsappService, "_schedule_postprocess_memory")
    @mock.patch.object(LangWhatsappService, "_send_presence_if_enabled")
    @mock.patch.object(LangWhatsappService, "_send_text")
    def test_process_queued_message_stores_runtime_metrics_in_studio_text(
        self,
        send_text_mock,
        _presence_mock,
        _postprocess_mock,
    ) -> None:
        service = LangWhatsappService()
        service.lang.ask_with_metadata = mock.Mock(
            return_value={
                "text": "Resposta pronta.",
                "tool_calls": [],
                "usage": {"completion_tokens": 258},
                "elapsed_seconds": 1.8,
            }
        )
        message = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-1",
            session_key="120363387414003541@g.us",
            input_text="teste",
            metadata_json={"reply_to": "120363387414003541@g.us"},
        )

        service.process_queued_message(message)

        message.refresh_from_db()
        self.assertEqual(
            message.response_text,
            "Resposta pronta.\n\n⏱ 1.8s ⚡ 258 tokens 🚀 143.3 t/s",
        )
        send_text_mock.assert_called_once_with(
            reply_to="120363387414003541@g.us",
            text="Resposta pronta.\n\n⏱ 1.8s ⚡ 258 tokens 🚀 143.3 t/s",
        )

    @mock.patch.object(LangWhatsappService, "_schedule_postprocess_memory")
    @mock.patch.object(LangWhatsappService, "_send_presence_if_enabled")
    @mock.patch.object(LangWhatsappService, "_send_text", side_effect=RuntimeError("Falha ao enviar texto WhatsApp: Timeout ao enviar mensagem para Evolution API."))
    def test_process_queued_message_keeps_generated_answer_when_whatsapp_delivery_times_out(
        self,
        _send_text_mock,
        _presence_mock,
        postprocess_mock,
    ) -> None:
        service = LangWhatsappService()
        service.lang.ask_with_metadata = mock.Mock(
            return_value={
                "text": "Resposta pronta.",
                "tool_calls": [],
                "usage": {"completion_tokens": 10},
                "elapsed_seconds": 1.0,
            }
        )
        message = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-1",
            session_key="120363387414003541@g.us",
            input_text="teste",
            metadata_json={"reply_to": "120363387414003541@g.us"},
        )

        service.process_queued_message(message)

        message.refresh_from_db()
        self.assertEqual(message.status, LangInboundMessage.STATUS_DONE)
        self.assertIn("Resposta pronta.", message.response_text)
        self.assertIn("falhou ao enviar WhatsApp", message.error_message)
        postprocess_mock.assert_not_called()

    @override_settings(LANG_WHATSAPP_FORCE_MODEL_ROUTER=True, LANG_WHATSAPP_USE_MODEL_ROUTER=True)
    @mock.patch.object(LangWhatsappService, "_schedule_postprocess_memory")
    @mock.patch.object(LangWhatsappService, "_send_presence_if_enabled")
    @mock.patch.object(LangWhatsappService, "_send_result")
    def test_process_queued_message_forces_model_router_for_capabilities(
        self,
        send_result_mock,
        _presence_mock,
        _postprocess_mock,
    ) -> None:
        service = LangWhatsappService()
        service.lang.ask_with_metadata = mock.Mock(
            return_value={
                "text": "Resposta pronta.",
                "tool_calls": [{"tool": "listar_capacidades"}],
                "usage": {},
                "elapsed_seconds": 0.4,
            }
        )

        message = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-1",
            session_key="120363387414003541@g.us",
            input_text="O que eu posso fazer dentro do meu sistema?",
            metadata_json={"reply_to": "120363387414003541@g.us"},
        )

        service.process_queued_message(message)

        service.lang.ask_with_metadata.assert_called_once()
        kwargs = service.lang.ask_with_metadata.call_args.kwargs
        self.assertTrue(kwargs["use_model_router"])
        self.assertTrue(kwargs["force_model_router"])
        send_result_mock.assert_called_once()


class LangGraphMetricsPropagationTests(TestCase):
    @mock.patch("apps.lang.routing.model.LMStudioClient.chat_with_options")
    def test_capabilities_route_keeps_model_router_usage(self, chat_mock) -> None:
        chat_mock.return_value = {
            "choices": [
                {
                    "message": {
                        "content": (
                            '{"route":"capabilities","should_use_tool":true,'
                            '"tool_name":"listar_capacidades",'
                            '"tool_arguments":{"query":"o que eu consigo fazer nesse sistema?"},'
                            '"final_answer":"","reason":"Usuario perguntou sobre capacidades."}'
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 1761, "completion_tokens": 50, "total_tokens": 1811},
            "_request_elapsed_seconds": 2.0528,
        }

        result = LangGraphService().ask_with_metadata(
            "O que eu consigo fazer nesse sistema?",
            use_model_router=True,
            use_memory_agent=False,
        )

        self.assertEqual(result["usage"]["completion_tokens"], 50)
        self.assertEqual(result["usage"]["total_tokens"], 1811)
        self.assertAlmostEqual(result["elapsed_seconds"], 2.0528)


class ToolPolicyAndHealthTests(SimpleTestCase):
    @override_settings(BOT_ADMINS="5511999999999@s.whatsapp.net")
    def test_tool_policy_blocks_sensitive_tool_for_non_admin(self) -> None:
        policy = ToolPolicyService()

        with self.assertRaises(ToolPolicyException):
            policy.enforce_policy(
                "alterar_status_totvs",
                ToolContext(user_key="5511888888888@s.whatsapp.net", session_key="group-1"),
            )

    @mock.patch.object(ToolHealthService, "check_totvs", return_value=False)
    def test_tool_health_raises_for_unhealthy_dependency(self, _health_mock) -> None:
        with self.assertRaises(ToolHealthException):
            ToolHealthService.validate_for_tool("alterar_status_totvs")


class LangRetryPolicyTests(SimpleTestCase):
    def test_retry_policy_classifies_common_error_types(self) -> None:
        self.assertEqual(LangRetryPolicy.classify_error("timeout externo")["kind"], "transient")
        self.assertEqual(LangRetryPolicy.classify_error("API key nao configurado")["kind"], "configuration")
        self.assertEqual(LangRetryPolicy.classify_error("acao nao permitida")["kind"], "permission")
        self.assertEqual(LangRetryPolicy.classify_error("falha desconhecida")["kind"], "definitive")

    def test_retry_policy_only_auto_retries_transient_errors_under_limit(self) -> None:
        self.assertTrue(
            LangRetryPolicy.can_auto_retry(
                error_message="timeout externo",
                attempt_count=1,
            )
        )
        self.assertFalse(
            LangRetryPolicy.can_auto_retry(
                error_message="API key nao configurado",
                attempt_count=1,
            )
        )
        self.assertFalse(
            LangRetryPolicy.can_auto_retry(
                error_message="timeout externo",
                attempt_count=2,
            )
        )


class CircuitBreakerTests(SimpleTestCase):
    def test_circuit_breaker_opens_after_threshold(self) -> None:
        tool_name = "consultar_totvs"
        for _ in range(CircuitBreakerService.FAILURE_THRESHOLD):
            CircuitBreakerService.record_failure(tool_name)

        with self.assertRaises(CircuitBreakerException):
            CircuitBreakerService.check_tool_is_open(tool_name)


class DocumentIngestionServiceTests(TestCase):
    @mock.patch("apps.lang.document_ingestion.KnowledgeBase.rebuild_index", return_value={"chunk_count": 1})
    @mock.patch("apps.lang.document_ingestion.RAGService.ingest_text", return_value=2)
    @mock.patch("apps.lang.document_ingestion.RAGService.delete_source", return_value=None)
    def test_create_from_text_registers_document_and_marks_ready(self, _delete_mock, ingest_mock, _rebuild_mock) -> None:
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            knowledge_dir = Path(temp_dir) / "knowledge"
            with override_settings(DATA_DIR=data_dir, LANG_KNOWLEDGE_DIR=knowledge_dir):
                document = DocumentIngestionService().create_from_text(
                    raw_text="Regra importante do projeto.",
                    source_name="regra_projeto",
                    uploaded_by="tester",
                )

        document.refresh_from_db()
        self.assertEqual(document.status, LangKnowledgeDocument.STATUS_READY)
        self.assertEqual(document.chunk_count, 2)
        self.assertTrue(document.normalized_source_path.endswith(".txt"))
        ingest_mock.assert_called_once()

    @mock.patch("apps.lang.document_ingestion.KnowledgeBase.rebuild_index", return_value={"chunk_count": 1})
    @mock.patch("apps.lang.document_ingestion.RAGService.ingest_text", return_value=1)
    @mock.patch("apps.lang.document_ingestion.RAGService.delete_source", return_value=None)
    def test_create_from_upload_supports_txt(self, _delete_mock, _ingest_mock, _rebuild_mock) -> None:
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            knowledge_dir = Path(temp_dir) / "knowledge"
            upload = SimpleUploadedFile("manual.txt", b"Texto operacional do agente.")
            with override_settings(DATA_DIR=data_dir, LANG_KNOWLEDGE_DIR=knowledge_dir):
                document = DocumentIngestionService().create_from_upload(
                    file_obj=upload,
                    original_name="manual.txt",
                    source_name="manual_operacional",
                    uploaded_by="tester",
                )

        self.assertEqual(document.status, LangKnowledgeDocument.STATUS_READY)
        self.assertEqual(document.source_type, "txt")


class LangVacationFilterTests(SimpleTestCase):
    def test_intent_router_rota_quando_colaborador_volta_de_ferias(self) -> None:
        decision = IntentRouter().decide("Gabriel Vinicius Caetano volta de férias quando?")

        self.assertEqual(decision.tool_name, "consultar_ferias_colaborador")
        self.assertEqual(decision.tool_arguments["direction"], "retorno")

    def test_intent_router_rota_quando_colaborador_sai_de_ferias(self) -> None:
        decision = IntentRouter().decide("quando o Gabriel vinicius caetano sai de ferias")

        self.assertEqual(decision.tool_name, "consultar_ferias_colaborador")
        self.assertEqual(decision.tool_arguments["direction"], "saida")

    def test_intent_router_rota_alguem_saiu_de_ferias_hoje_para_listagem(self) -> None:
        decision = IntentRouter().decide("Alguém saiu de férias hoje?")

        self.assertEqual(decision.tool_name, "listar_saidas_ferias")
        self.assertEqual(decision.route, "ferias")

    def test_intent_router_rota_quem_falta_voltar_de_ferias_ainda_desse_mes(self) -> None:
        decision = IntentRouter().decide("Quem falta voltar de férias ainda desse mês?")

        self.assertEqual(decision.tool_name, "listar_retornos_ferias")

    def test_intent_router_rota_quem_ainda_vai_sair_de_ferias_esse_mes(self) -> None:
        decision = IntentRouter().decide("quem ainda vai sair de ferias esse mes?")

        self.assertEqual(decision.tool_name, "listar_saidas_ferias")

    def test_intent_router_rota_quem_volta_de_ferias_nesse_mes_que_saiu_mes_passado(self) -> None:
        decision = IntentRouter().decide("quem volta de ferias nesse mes que saiu mes passado?")

        self.assertEqual(decision.tool_name, "listar_retornos_ferias")

    def test_intent_router_rota_quem_sai_de_ferias_essa_semana(self) -> None:
        decision = IntentRouter().decide("quem sai de ferias essa semana?")

        self.assertEqual(decision.tool_name, "listar_saidas_ferias")

    def test_intent_router_rota_quem_volta_de_ferias_essa_semana(self) -> None:
        decision = IntentRouter().decide("quem volta de ferias essa semana?")

        self.assertEqual(decision.tool_name, "listar_retornos_ferias")

    def test_intent_router_rota_quem_so_volta_de_ferias_mes_que_vem(self) -> None:
        decision = IntentRouter().decide("quem so volta de ferias mes que vem?")

        self.assertEqual(decision.tool_name, "listar_retornos_ferias")

    def test_intent_router_rota_quem_sai_de_ferias_mes_que_vem(self) -> None:
        decision = IntentRouter().decide("quem sai de ferias mes que vem?")

        self.assertEqual(decision.tool_name, "listar_saidas_ferias")

    def test_intent_router_rota_todas_as_pessoas_do_mes_passado_ja_voltaram(self) -> None:
        decision = IntentRouter().decide("todas as pessoas do mes passado ja voltaram de ferias ou tem alguem ainda de ferias?")

        self.assertEqual(decision.tool_name, "resumir_ferias_periodo")

    def test_intent_router_rota_todas_as_pessoas_desse_mes_ja_sairam(self) -> None:
        decision = IntentRouter().decide("Todas as pessoas desse mes ja sairam de ferias")

        self.assertEqual(decision.tool_name, "resumir_ferias_periodo")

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
        self.assertEqual(
            filter_calls[0].kwargs,
            {"data_saida__gte": date(result["year"], 5, 1), "data_saida__lte": date(result["year"], 5, 31)},
        )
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
    def test_listar_saidas_ferias_supports_remaining_current_month(self, objects_mock) -> None:
        queryset = objects_mock.select_related.return_value.order_by.return_value
        queryset.filter.return_value = queryset
        queryset.__iter__ = mock.Mock(return_value=iter([]))

        with mock.patch("apps.lang.tools.vacations.date") as date_mock:
            date_mock.today.return_value = date(2026, 5, 26)
            date_mock.side_effect = lambda *args, **kwargs: date(*args, **kwargs)

            result = ListarSaidasFeriasTool().run(
                {"query": "quem ainda vai sair de ferias esse mes?"},
                context=mock.Mock(),
            )

        self.assertTrue(result["success"])
        self.assertEqual(result["mode"], "month_range")
        self.assertEqual(result["remaining_from"], date(2026, 5, 26))
        filter_calls = queryset.filter.call_args_list
        self.assertEqual(
            filter_calls[0].kwargs,
            {"data_saida__gte": date(2026, 5, 1), "data_saida__lte": date(2026, 5, 31)},
        )
        self.assertEqual(filter_calls[1].kwargs, {"data_saida__gte": date(2026, 5, 26)})

    @mock.patch("apps.lang.tools.vacations.Ferias.objects")
    def test_listar_retornos_ferias_supports_current_week(self, objects_mock) -> None:
        queryset = objects_mock.select_related.return_value.order_by.return_value
        queryset.filter.return_value = queryset
        queryset.__iter__ = mock.Mock(return_value=iter([]))

        with mock.patch("apps.lang.tools.vacations.date") as date_mock:
            date_mock.today.return_value = date(2026, 5, 26)
            date_mock.side_effect = lambda *args, **kwargs: date(*args, **kwargs)

            result = ListarRetornosFeriasTool().run(
                {"query": "quem volta de ferias essa semana?"},
                context=mock.Mock(),
            )

        self.assertTrue(result["success"])
        self.assertEqual(result["mode"], "week")
        self.assertEqual(result["date_from"], date(2026, 5, 25))
        self.assertEqual(result["date_to"], date(2026, 5, 31))
        self.assertEqual(
            queryset.filter.call_args_list[0].kwargs,
            {"data_retorno__gte": date(2026, 5, 25), "data_retorno__lte": date(2026, 5, 31)},
        )

    @mock.patch("apps.lang.tools.vacations.Ferias.objects")
    def test_listar_retornos_ferias_supports_cross_period_hint_for_previous_month_departures(self, objects_mock) -> None:
        queryset = objects_mock.select_related.return_value.order_by.return_value
        queryset.filter.return_value = queryset
        queryset.__iter__ = mock.Mock(return_value=iter([]))

        with mock.patch("apps.lang.tools.vacations.date") as date_mock:
            date_mock.today.return_value = date(2026, 5, 26)
            date_mock.side_effect = lambda *args, **kwargs: date(*args, **kwargs)

            result = ListarRetornosFeriasTool().run(
                {"query": "quem volta de ferias nesse mes que saiu mes passado?"},
                context=mock.Mock(),
            )

        self.assertTrue(result["success"])
        self.assertEqual(result["mode"], "month_range")
        filter_calls = queryset.filter.call_args_list
        self.assertEqual(
            filter_calls[0].kwargs,
            {"data_retorno__gte": date(2026, 5, 1), "data_retorno__lte": date(2026, 5, 31)},
        )
        self.assertEqual(
            filter_calls[1].kwargs,
            {"data_saida__gte": date(2026, 4, 1), "data_saida__lte": date(2026, 4, 30)},
        )


class LangVacationAnswerFormattingTests(SimpleTestCase):
    def test_format_ferias_list_answer_explains_remaining_current_month(self) -> None:
        service = LangService()

        text = service._format_ferias_list_answer(
            "listar_saidas_ferias",
            {
                "mode": "month_range",
                "month": 5,
                "year": 2026,
                "remaining_from": date(2026, 5, 26),
                "items": [{"nome": "Ana", "departamento": "Financeiro"}],
            },
        )

        self.assertIn("Saidas de ferias em 05/2026", text)
        self.assertIn("somente a partir de 26/05/2026", text)

    def test_format_ferias_list_answer_explains_cross_period_hint(self) -> None:
        service = LangService()

        text = service._format_ferias_list_answer(
            "listar_retornos_ferias",
            {
                "mode": "month_range",
                "month": 5,
                "year": 2026,
                "saida_periodo_anterior": "filtrando quem saiu em 04/2026",
                "items": [{"nome": "Bruno", "departamento": "RH"}],
            },
        )

        self.assertIn("Retornos de ferias em 05/2026", text)
        self.assertIn("filtrando quem saiu em 04/2026", text)

    def test_format_resumo_ferias_answer_explains_all_have_returned(self) -> None:
        text = format_resumo_ferias_answer(
            {
                "month": 4,
                "year": 2026,
                "summary": {
                    "total_saiu": 8,
                    "ja_sairam": 8,
                    "faltam_sair": 0,
                    "ja_voltou": 8,
                    "ainda_fora": 0,
                },
                "department_impact": {},
            }
        )

        self.assertIn("todas as pessoas desse periodo ja voltaram de ferias", text.lower())

    def test_format_resumo_ferias_answer_explains_people_still_pending(self) -> None:
        text = format_resumo_ferias_answer(
            {
                "month": 5,
                "year": 2026,
                "summary": {
                    "total_saiu": 10,
                    "ja_sairam": 7,
                    "faltam_sair": 3,
                    "ja_voltou": 4,
                    "ainda_fora": 6,
                },
                "department_impact": {},
            }
        )

        self.assertIn("ainda faltam 3 pessoa(s) sair de ferias neste mes", text.lower())
        self.assertIn("ainda tem 6 pessoa(s) de ferias desse periodo", text.lower())


class LangVacationCollaboratorToolTests(BlockIntegrationDataMixin, TransactionTestCase):
    def test_consultar_ferias_colaborador_retorna_data_de_saida(self) -> None:
        colaborador = Colaborador.objects.create(nome="Gabriel Vinicius Caetano", email="gabriel.caetano@printi.com.br")
        Ferias.objects.create(
            colaborador=colaborador,
            data_saida=date(2026, 7, 1),
            data_retorno=date(2026, 7, 15),
            mes_ref=7,
            ano_ref=2026,
        )

        result = ConsultarFeriasColaboradorTool().run(
            {
                "query": "quando o Gabriel Vinicius Caetano sai de ferias",
                "direction": "saida",
            },
            context=ToolContext(user_key="user", session_key="group"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["direction"], "saida")
        self.assertEqual(result["ferias"]["data_saida"], date(2026, 7, 1))

    def test_consultar_ferias_colaborador_remove_frase_passada_do_nome(self) -> None:
        tool = ConsultarFeriasColaboradorTool()

        self.assertEqual(
            tool._extract_term("Quando o Gabriel Vinicius Caetano saiu de ferias?"),
            "Gabriel Vinicius Caetano",
        )
        self.assertEqual(tool._direction({}, "Quando o Gabriel Vinicius Caetano saiu de ferias?"), "saida")

    def test_resolve_colaborador_ignora_palavras_da_pergunta(self) -> None:
        gabriel = Colaborador.objects.create(nome="Gabriel Vinicius Caetano", email="gabriel.caetano@printi.com.br")
        Colaborador.objects.create(nome="Anderson Gabriel de Almeida Silva", email="anderson.almeida@printi.com.br")
        Colaborador.objects.create(nome="Gabriel Trajano de Lacerda", email="gabriel.lacerda@printi.com.br")

        colaborador, candidates, status = _resolve_collaborator(
            "Quando o Gabriel Vinicius Caetano saiu de ferias?",
            mock.Mock(),
        )

        self.assertEqual(status, "")
        self.assertEqual(colaborador, gabriel)
        self.assertEqual(candidates, [gabriel])

    def test_consultar_ferias_colaborador_retorna_data_de_retorno(self) -> None:
        colaborador = Colaborador.objects.create(nome="Gabriel Vinicius Caetano", email="gabriel.caetano@printi.com.br")
        Ferias.objects.create(
            colaborador=colaborador,
            data_saida=date(2026, 7, 1),
            data_retorno=date(2026, 7, 15),
            mes_ref=7,
            ano_ref=2026,
        )

        result = ConsultarFeriasColaboradorTool().run(
            {
                "query": "Gabriel Vinicius Caetano volta de ferias quando?",
                "direction": "retorno",
            },
            context=ToolContext(user_key="user", session_key="group"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["direction"], "retorno")
        self.assertEqual(result["ferias"]["data_retorno"], date(2026, 7, 15))


class LangKanbanizeToolTests(TestCase):
    def test_router_identifies_entrega_envio_column_queries(self) -> None:
        decision = IntentRouter().decide("quais cards estao na logistica?")

        self.assertEqual(decision.route, "tool")
        self.assertEqual(decision.tool_name, "consultar_entrega_envio_kanbanize")

    def test_router_identifies_bulk_docusign_status_for_entrega_envio(self) -> None:
        decision = IntentRouter().decide(
            "consultar todos os status desses cards dessas 3 colunas na logistica aguardando presencial e recebido pelo colaborador"
        )

        self.assertEqual(decision.route, "tool")
        self.assertEqual(decision.tool_name, "consultar_status_entrega_envio_docusign")

    def test_registrar_chegada_strips_command_prefix_before_confirmation(self) -> None:
        registry = ToolRegistry()

        result = registry.run(
            "registrar_chegada_kanbanize",
            {"query": "chegou PRINTI123"},
            context=ToolContext(
                user_key="5511999999999@s.whatsapp.net",
                session_key="120363387414003541@g.us",
            ),
        )

        self.assertTrue(result["needs_confirmation"])
        self.assertEqual(result["action_summary"]["term"], "PRINTI123")
        self.assertIn("PRINTI123", result["message"])

    @mock.patch("apps.core.models.OperationalSettings.get_solo")
    @mock.patch("apps.kanbanize.client.KanbanizeAPI")
    @mock.patch("apps.kanbanize.services.KanbanizeDeliveryBoardService.list_cards")
    def test_consultar_entrega_envio_filters_selected_column_and_returns_cards(
        self,
        list_cards_mock,
        api_cls,
        settings_mock,
    ) -> None:
        settings_mock.return_value = mock.Mock(
            kanbanize_base_url="https://fmimpressosltda.kanbanize.com",
            kanbanize_api_key="secret",
            kanbanize_board_id=75,
            kanbanize_person_name_field_id=None,
        )
        api = api_cls.return_value
        api._make_request.return_value = {"dados": []}
        created_at = timezone.now() - timedelta(days=2)
        list_cards_mock.return_value = {
            "success": True,
            "workflow_name": "Entrega  / Envio",
            "workflow_id": 209,
            "columns": [
                {
                    "name": "Na Logistica",
                    "column_id": 1429,
                    "cards": [
                        {
                            "card_id": 74567,
                            "title": "PRINTI758",
                            "column_id": 1429,
                            "created_at": created_at,
                            "custom_fields": [
                                {"name": "Nome", "display_value": "Joao Victor"},
                                {"name": "Modelo", "display_value": "Latitude 3420"},
                            ],
                        }
                    ],
                }
            ],
        }

        result = ConsultarEntregaEnvioKanbanizeTool().run(
            {"query": "quais cards estao na logistica?"},
            context=ToolContext(user_key="user", session_key="group"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(result["columns"]), 1)
        self.assertEqual(result["columns"][0]["name"], "Na Logistica")
        self.assertEqual(result["columns"][0]["items"][0]["card_title"], "PRINTI758")
        self.assertEqual(result["columns"][0]["items"][0]["nome_colaborador"], "Joao Victor")
        list_cards_mock.assert_called_once()
        self.assertEqual(
            list_cards_mock.call_args.kwargs["column_names"],
            ["Na Logistica"],
        )

    @mock.patch("apps.core.models.OperationalSettings.get_solo")
    @mock.patch("apps.kanbanize.client.KanbanizeAPI")
    @mock.patch("apps.kanbanize.services.KanbanizeDeliveryBoardService.list_cards")
    @mock.patch("apps.docusign.services.DocuSignService.process_terms")
    def test_consultar_status_entrega_envio_docusign_validates_name_and_machine(
        self,
        process_terms_mock,
        list_cards_mock,
        api_cls,
        settings_mock,
    ) -> None:
        settings_mock.return_value = mock.Mock(
            kanbanize_base_url="https://fmimpressosltda.kanbanize.com",
            kanbanize_api_key="secret",
            kanbanize_board_id=75,
            kanbanize_person_name_field_id=None,
        )
        api = api_cls.return_value
        api._make_request.return_value = {"dados": []}
        list_cards_mock.return_value = {
            "success": True,
            "workflow_name": "Entrega  / Envio",
            "workflow_id": 209,
            "columns": [
                {
                    "name": "Na Logistica",
                    "column_id": 1429,
                    "cards": [
                        {
                            "card_id": 74567,
                            "title": "PRINTI758",
                            "column_id": 1429,
                            "custom_fields": [
                                {"name": "Nome", "display_value": "Joao Victor Fonseca"},
                                {"name": "Modelo", "display_value": "Latitude 3440"},
                            ],
                        }
                    ],
                }
            ],
        }
        process_terms_mock.return_value = [
            mock.Mock(
                status="completed",
                message="ok",
                pending_signers=[],
                matched_row_text="PRINTI758 Para: Joao Victor Fonseca Concluido",
                needs_auth=False,
                auth_url="",
                auth_session_id="",
            ),
            mock.Mock(
                status="completed",
                message="ok",
                pending_signers=[],
                matched_row_text="Joao Victor Fonseca Latitude 3440 Concluido",
                needs_auth=False,
                auth_url="",
                auth_session_id="",
            ),
            mock.Mock(
                status="completed",
                message="ok",
                pending_signers=[],
                matched_row_text="Joao Victor Fonseca Latitude 3440 Concluido",
                needs_auth=False,
                auth_url="",
                auth_session_id="",
            ),
        ]

        result = ConsultarStatusEntregaEnvioDocuSignTool().run(
            {"query": "consultar todos os status desses cards dessas 3 colunas na logistica"},
            context=ToolContext(user_key="user", session_key="group"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["summary"]["completed"], 1)
        self.assertEqual(result["summary"]["mismatch"], 0)
        item = result["columns"][0]["items"][0]
        self.assertEqual(item["status"], "completed")
        self.assertTrue(item["validated_match"])


class LangDatabaseManagementToolTests(BlockIntegrationDataMixin, TransactionTestCase):
    def test_alterar_colaborador_parses_natural_text_requires_confirmation_and_audits(self) -> None:
        Colaborador.objects.create(nome="Ana Carolina", gestor="Maria Antiga", departamento="TI")
        Colaborador.objects.create(nome="Carlos Silva", departamento="TI")
        tool = AlterarColaboradorTool()

        preview = tool.run(
            {"query": "A Ana Carolina trocou de gestor, agora é o Carlos Silva"},
            context=ToolContext(user_key="5511999999999@s.whatsapp.net", session_key="group-1"),
        )

        self.assertTrue(preview["needs_confirmation"])
        self.assertEqual(preview["pending_arguments"]["term"], "Ana Carolina")
        self.assertEqual(preview["pending_arguments"]["field"], "gestor")
        self.assertEqual(preview["pending_arguments"]["new_value"], "Carlos Silva")

        result = tool.run(
            {**preview["pending_arguments"], "confirmed": True},
            context=ToolContext(user_key="5511999999999@s.whatsapp.net", session_key="group-1"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(Colaborador.objects.get(nome="Ana Carolina").gestor, "Carlos Silva")
        audit = LangDatabaseChangeAudit.objects.get()
        self.assertEqual(audit.action, LangDatabaseChangeAudit.ACTION_UPDATE)
        self.assertEqual(audit.collaborator_name, "Ana Carolina")
        self.assertEqual(audit.field_name, "gestor")
        self.assertEqual(audit.old_value, "Maria Antiga")
        self.assertEqual(audit.new_value, "Carlos Silva")

    def test_criar_colaborador_parses_natural_text_requires_confirmation_and_audits(self) -> None:
        tool = CriarColaboradorTool()

        preview = tool.run(
            {"query": "Entrou uma pessoa nova hoje, o nome é João da Silva Prado, no setor de Engenharia."},
            context=ToolContext(user_key="5511999999999@s.whatsapp.net", session_key="group-1"),
        )

        self.assertTrue(preview["needs_confirmation"])
        self.assertEqual(preview["pending_arguments"]["nome"], "João da Silva Prado")
        self.assertEqual(preview["pending_arguments"]["departamento"], "Engenharia")

        result = tool.run(
            {**preview["pending_arguments"], "confirmed": True},
            context=ToolContext(user_key="5511999999999@s.whatsapp.net", session_key="group-1"),
        )

        self.assertTrue(result["success"])
        self.assertTrue(Colaborador.objects.filter(nome="João da Silva Prado", departamento="Engenharia").exists())
        audit = LangDatabaseChangeAudit.objects.get()
        self.assertEqual(audit.action, LangDatabaseChangeAudit.ACTION_CREATE)
        self.assertEqual(audit.collaborator_name, "João da Silva Prado")

    def test_tool_registry_preserves_pending_arguments_for_db_confirmation(self) -> None:
        Colaborador.objects.create(nome="Sofia", departamento="Produto")
        registry = ToolRegistry()

        result = registry.run(
            "alterar_colaborador",
            {"query": "Muda o departamento da Sofia para Financeiro"},
            context=ToolContext(user_key="5511999999999@s.whatsapp.net", session_key="group-1"),
        )

        self.assertTrue(result["needs_confirmation"])
        self.assertEqual(
            result["pending_arguments"],
            {"term": "Sofia", "field": "departamento", "new_value": "Financeiro"},
        )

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

    def test_new_question_does_not_resume_stale_candidate_confirmation(self) -> None:
        service = LangService()
        service.session_manager.store_pending_confirmation(
            user_key="user-1",
            session_key="session-1",
            tool_name="consultar_colaborador",
            original_text="Gabriel tem usuario no totvs?",
            candidates=[
                {"nome": "GABRIEL VINICIUS CAETANO", "email": "gabriel.caetano@printi.com.br", "login_ad": "gabriel.caetano"},
                {"nome": "ANDERSON GABRIEL DE ALMEIDA SILVA", "email": "anderson.almeida@printi.com.br", "login_ad": "anderson.almeida"},
            ],
        )

        result = service._resume_pending_confirmation(
            text="Quando o Gabriel Vinicius Caetano saiu de ferias?",
            user_key="user-1",
            session_key="session-1",
        )

        self.assertIsNone(result)
        self.assertFalse(LangSessionState.objects.get(user_key="user-1", session_key="session-1").is_active)

    @mock.patch("apps.docusign.services.DocuSignAuthSessionManager.finalize")
    def test_resume_pending_external_auth_retries_original_tool(self, finalize_mock) -> None:
        service = LangService()
        service.tool_registry = mock.Mock()
        service.tool_registry.run.return_value = {
            "tool": "consultar_docusign_termo",
            "success": True,
            "term": "PRINTI123",
            "status": "pending",
            "message": "Documento pendente.",
            "pending_signers": ["Gabriel"],
        }

        service._store_pending_external_auth(
            user_key="user-1",
            session_key="session-1",
            tool_name="consultar_docusign_termo",
            original_text="Gabriel vinicius tem termo?",
            arguments={
                "term": "PRINTI123",
                "query": "Gabriel vinicius tem termo?",
                "original_text": "Gabriel vinicius tem termo?",
                "auth_session_id": "auth-123",
            },
        )

        result = service._resume_pending_confirmation(
            text="feito",
            user_key="user-1",
            session_key="session-1",
        )

        self.assertIsNotNone(result)
        finalize_mock.assert_called_once_with("auth-123")
        service.tool_registry.run.assert_called_once()
        called_arguments = service.tool_registry.run.call_args.args[1]
        self.assertNotIn("auth_session_id", called_arguments)
        self.assertIn("Documento pendente.", result["text"])

    def test_resume_external_auth_session_retries_without_feito(self) -> None:
        service = LangService()
        service.tool_registry = mock.Mock()
        service.tool_registry.run.return_value = {
            "tool": "consultar_docusign_termo",
            "success": True,
            "term": "PRINTI123",
            "status": "pending",
            "message": "Documento pendente.",
            "pending_signers": ["Gabriel"],
        }

        service._store_pending_external_auth(
            user_key="user-1",
            session_key="session-1",
            tool_name="consultar_docusign_termo",
            original_text="Gabriel vinicius tem termo?",
            arguments={
                "term": "PRINTI123",
                "query": "Gabriel vinicius tem termo?",
                "original_text": "Gabriel vinicius tem termo?",
                "auth_session_id": "auth-123",
            },
        )

        result = service.resume_external_auth_session(
            auth_session_id="auth-123",
            user_key="user-1",
            session_key="session-1",
        )

        self.assertIsNotNone(result)
        service.tool_registry.run.assert_called_once()
        self.assertIn("Documento pendente.", result["text"])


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

        inbound = LangInboundMessage.objects.create(
            user_key="user-1",
            session_key="group-1",
            input_text="quem sai de ferias hoje?",
            response_text="Hoje 2 pessoas saem de ferias.",
            status=LangInboundMessage.STATUS_DONE,
        )
        LangExecutionRun.objects.create(
            inbound_message=inbound,
            user_key="user-1",
            session_key="group-1",
            route_name="tool",
            tool_name="listar_saidas_ferias",
            response_text="Hoje 2 pessoas saem de ferias.",
            status=LangExecutionRun.STATUS_COMPLETED,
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
        self.assertContains(response, "Pendências de sessão")
        self.assertContains(response, "Estas pendências vêm do estado ativo da conversa")
        self.assertContains(response, "listar_saidas_ferias")

    def test_studio_filters_messages_by_status_and_query(self) -> None:
        user = get_user_model().objects.create_user(
            username="studio-filter-user",
            password="secret123",
        )
        self.client.force_login(user)
        LangInboundMessage.objects.create(
            user_key="user-1",
            session_key="group-1",
            input_text="quem sai de ferias hoje?",
            response_text="OK",
            status=LangInboundMessage.STATUS_DONE,
        )
        LangInboundMessage.objects.create(
            user_key="user-2",
            session_key="group-1",
            input_text="erro operacional",
            error_message="timeout externo",
            status=LangInboundMessage.STATUS_FAILED,
        )

        response = self.client.get("/lang/studio/", {"status": "FAILED", "q": "erro"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "erro operacional")
        self.assertNotContains(response, "quem sai de ferias hoje?")

    def test_studio_live_filters_use_htmx_without_page_push(self) -> None:
        user = get_user_model().objects.create_user(
            username="studio-live-user",
            password="secret123",
        )
        self.client.force_login(user)

        response = self.client.get("/lang/studio/live/", {"status": "FAILED"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="studio-live"')
        self.assertContains(response, 'data-live-url="/lang/studio/live/?status=FAILED"')
        self.assertContains(response, 'hx-target="#studio-live"')
        self.assertContains(response, 'hx-swap="outerHTML"')
        self.assertContains(response, 'window._studioPollingInterval')
        self.assertContains(response, 'async function refreshStudioLive()')
        self.assertContains(response, "fetch(liveUrl, {")
        self.assertContains(response, 'window.studioPollingPaused')
        self.assertContains(response, 'data-studio-interactive-zone')
        self.assertNotContains(response, 'hx-get="/lang/studio/live/?status=FAILED"')
        self.assertNotContains(response, 'hx-trigger="studio:poll"')
        self.assertNotContains(response, 'hx-trigger="every 4s')
        self.assertNotContains(response, 'hx-trigger="load, every 4s')
        self.assertNotContains(response, "change from:select")
        self.assertNotContains(response, "hx-push-url")

    def test_message_cancel_only_cancels_active_messages(self) -> None:
        user = get_user_model().objects.create_user(
            username="studio-cancel-user",
            password="secret123",
        )
        self.client.force_login(user)
        pending = LangInboundMessage.objects.create(
            user_key="user-1",
            session_key="group-1",
            input_text="mensagem pendente",
            status=LangInboundMessage.STATUS_PENDING,
        )
        done = LangInboundMessage.objects.create(
            user_key="user-2",
            session_key="group-1",
            input_text="mensagem concluida",
            status=LangInboundMessage.STATUS_DONE,
        )

        response = self.client.post(reverse("lang:studio_message_cancel", args=[pending.id]))
        pending.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(pending.status, LangInboundMessage.STATUS_CANCELLED)

        response = self.client.post(reverse("lang:studio_message_cancel", args=[done.id]))
        done.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(done.status, LangInboundMessage.STATUS_DONE)

    @mock.patch("apps.lang.views.DocumentIngestionService.reprocess_document")
    def test_studio_reprocesses_knowledge_document(self, reprocess_mock) -> None:
        user = get_user_model().objects.create_user(
            username="studio-doc-user",
            password="secret123",
        )
        self.client.force_login(user)
        document = LangKnowledgeDocument.objects.create(
            title="Manual",
            source_name="manual.txt",
            raw_file_path="/tmp/manual.txt",
            source_type="txt",
            status=LangKnowledgeDocument.STATUS_READY,
        )
        reprocess_mock.return_value = document

        response = self.client.post(reverse("lang:studio_document_reprocess", args=[document.id]))

        self.assertEqual(response.status_code, 302)
        reprocess_mock.assert_called_once()


class LangStudioRuntimeServiceTests(TestCase):
    def test_clear_whatsapp_runtime_queue_cancels_only_open_whatsapp_messages(self) -> None:
        pending = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-1",
            session_key="group-1",
            input_text="pendente",
            status=LangInboundMessage.STATUS_PENDING,
        )
        processing = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-2",
            session_key="group-1",
            input_text="processando",
            status=LangInboundMessage.STATUS_PROCESSING,
        )
        done = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-3",
            session_key="group-1",
            input_text="concluida",
            status=LangInboundMessage.STATUS_DONE,
        )

        updated = clear_whatsapp_runtime_queue()

        self.assertEqual(updated, 2)
        pending.refresh_from_db()
        processing.refresh_from_db()
        done.refresh_from_db()
        self.assertEqual(pending.status, LangInboundMessage.STATUS_CANCELLED)
        self.assertEqual(processing.status, LangInboundMessage.STATUS_CANCELLED)
        self.assertEqual(done.status, LangInboundMessage.STATUS_DONE)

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
        self.assertEqual(LangToolAudit.objects.filter(execution_run=run).count(), 1)

    def test_studio_service_groups_timeline_steps_by_phase(self) -> None:
        runtime = LangStudioRuntimeService()
        message = runtime.enqueue_message(
            text="quem sai de ferias hoje",
            user_key="user-1",
            session_key="group-1",
            channel="whatsapp",
        )
        run = runtime.start_run(message=message)
        route = runtime.start_step(run=run, step_name="route_with_model", step_order=1)
        route.duration_ms = 120
        route.save(update_fields=["duration_ms"])
        tool = runtime.start_step(run=run, step_name="run_tool:listar_saidas_ferias", step_order=2)
        tool.duration_ms = 1800
        tool.save(update_fields=["duration_ms"])
        memory = runtime.start_step(run=run, step_name="memory_agent_consolidation", step_order=3)
        memory.duration_ms = 300
        memory.save(update_fields=["duration_ms"])
        runtime.complete_run(
            run=run,
            route_name="tool",
            tool_name="listar_saidas_ferias",
            response_text="OK",
        )

        timeline = LangStudioService().message_timeline(message)

        self.assertEqual(len(timeline), 1)
        self.assertEqual(timeline[0]["slowest_step"].step_name, "run_tool:listar_saidas_ferias")
        phase_labels = [phase["label"] for phase in timeline[0]["phases"]]
        self.assertIn("Roteamento", phase_labels)
        self.assertIn("Tool", phase_labels)
        self.assertIn("Memória", phase_labels)

    def test_whatsapp_queue_processes_pending_messages_in_arrival_order(self) -> None:
        service = LangWhatsappService()
        processed: list[str] = []

        first = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-1",
            session_key="group-1",
            input_text="primeira",
            metadata_json={"reply_to": "group-1"},
        )
        second = LangInboundMessage.objects.create(
            channel="whatsapp",
            user_key="user-2",
            session_key="group-1",
            input_text="segunda",
            metadata_json={"reply_to": "group-1"},
        )

        def fake_process(message: LangInboundMessage) -> LangInboundMessage:
            processed.append(message.input_text)
            message.status = LangInboundMessage.STATUS_DONE
            message.save(update_fields=["status", "updated_at"])
            return message

        with mock.patch.object(service, "process_queued_message", side_effect=fake_process):
            service.process_pending_queue(session_key="group-1")

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(processed, ["primeira", "segunda"])
        self.assertEqual(first.status, LangInboundMessage.STATUS_DONE)
        self.assertEqual(second.status, LangInboundMessage.STATUS_DONE)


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
    )
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService.handle")
    def test_webhook_routes_allowed_group_to_lang(self, lang_handle_mock) -> None:
        response = self.client.post(
            reverse("legacy_webhook"),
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
    )
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService.handle")
    def test_webhook_ignores_messages_from_non_allowed_group(self, lang_handle_mock) -> None:
        response = self.client.post(
            reverse("legacy_webhook"),
            data=self._payload(
                remote_jid="120363377188977590@g.us",
                participant="5511999999999@s.whatsapp.net",
                text="oi",
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ignored")
        self.assertEqual(response.json()["reason"], "group not allowed")
        lang_handle_mock.assert_not_called()

    @override_settings(
        BOT_ALLOWED_GROUP="120363387414003541@g.us",
    )
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService.handle")
    def test_webhook_ignores_bot_echo_with_metrics_footer(self, lang_handle_mock) -> None:
        response = self.client.post(
            reverse("legacy_webhook"),
            data=self._payload(
                remote_jid="120363387414003541@g.us",
                participant="235020677550107@lid",
                text="👤 AMANDA TESTE\n\n⏱ 2.5s ⚡ 0 tokens 🚀 0.0 t/s",
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ignored")
        self.assertEqual(response.json()["reason"], "bot echo")
        lang_handle_mock.assert_not_called()

    @override_settings(
        BOT_ALLOWED_GROUP="120363387414003541@g.us",
    )
    @mock.patch("apps.lang.whatsapp_service.LangWhatsappService.handle")
    def test_webhook_uses_lang_channel(self, lang_handle_mock) -> None:
        response = self.client.post(
            reverse("legacy_webhook"),
            data=self._payload(
                remote_jid="120363387414003541@g.us",
                text="oi",
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        lang_handle_mock.assert_called_once()
