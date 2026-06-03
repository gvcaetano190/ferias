from __future__ import annotations

from datetime import date, datetime
from typing import Any

from apps.lang.memory.service import MemoryService
from apps.lang.models import LangConversationLog, LangSessionState
from apps.lang.prompts import build_system_prompt
from apps.lang.rag.agent import RagAgent
from apps.lang.rag.knowledge_base import KnowledgeBase
from apps.lang.routing.model import ModelRouter
from apps.lang.routing.router import IntentRouter
from apps.lang.responders import (
    format_action_result_answer,
    format_agenda_tasks_answer,
    format_aguardando_ativo_kanbanize_answer,
    format_alertas_kanbanize_answer,
    format_alterar_totvs_answer,
    format_capabilities_answer,
    format_dashboard_answer,
    format_documento_answer,
    format_docusign_answer,
    format_entrega_envio_kanbanize_answer,
    format_fila_final_block_answer,
    format_logs_block_answer,
    format_message_only_answer,
    format_prever_acoes_block_answer,
    format_resumo_ferias_answer,
    format_status_entrega_envio_docusign_answer,
    format_ultima_sincronizacao_answer,
)
from apps.lang.session_manager import LangSessionManager
from apps.lang.tool_registry import ToolRegistry
from apps.lang.tools import ToolContext
from integrations.lmstudio.client import LMStudioClient, LMStudioClientError


class LangService:
    """Entrada publica do app Lang para testes locais via terminal."""

    def __init__(self, client: LMStudioClient | None = None) -> None:
        self.client = client or LMStudioClient()
        self.memory_service = MemoryService()
        self.knowledge_base = KnowledgeBase()
        self.rag_agent = RagAgent(
            memory_service=self.memory_service,
        )
        self.intent_router = IntentRouter(self.knowledge_base)
        self.tool_registry = ToolRegistry()
        self.model_router = ModelRouter(self.client)
        self.session_manager = LangSessionManager()


    def ask_with_metadata(
        self,
        text: str,
        *,
        user_key: str = "terminal",
        session_key: str = "",
        system_prompt: str | None = None,
        profile: str = "normal",
        direct: bool = False,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        use_model_router: bool = True,
        use_memory_agent: bool = True,
    ) -> dict[str, Any]:
        from apps.lang.graph.service import LangGraphService

        return LangGraphService().ask_with_metadata(
            text,
            user_key=user_key,
            session_key=session_key,
            system_prompt=system_prompt,
            profile=profile,
            direct=direct,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            use_model_router=use_model_router,
            use_memory_agent=use_memory_agent,
        )

    def _validate_and_adjust_decision(self, text: str, decision) -> Any:
        normalized = " ".join((text or "").strip().lower().split())
        clarify_message = ""
        if not decision.should_use_tool and decision.route == "chat":
            clarify_message = self._build_clarification_message(normalized)
        if clarify_message:
            decision.route = "clarify"
            decision.should_use_tool = False
            decision.tool_name = ""
            decision.tool_arguments = {}
            decision.final_answer = clarify_message
            decision.reason = "Mensagem ambigua ou curta demais para decidir com seguranca."
            return decision
        collaborator_signals = (
            "todos os dados",
            "todas as informações",
            "todas as informacoes",
            "quero saber os dados",
            "quero saber todos os dados",
            "ficha",
            "detalhes",
            "email",
            "login",
            "departamento",
            "vpn",
            " ad ",
        )
        if decision.route not in {"tool", "ferias", "capabilities"} and any(signal in f" {normalized} " for signal in collaborator_signals):
            decision.route = "colaborador"
            decision.should_use_tool = True
            decision.tool_name = "consultar_colaborador"
            decision.tool_arguments = decision.tool_arguments or {}
            if "term" not in decision.tool_arguments and "query" not in decision.tool_arguments:
                decision.tool_arguments["term"] = text
            decision.reason = decision.reason or "Pergunta pede dados completos de colaborador."
        if decision.route not in {"tool", "ferias", "capabilities"} and "gestor" in normalized:
            decision.route = "gestor"
            decision.should_use_tool = True
            decision.tool_name = "consultar_gestor"
            decision.tool_arguments = decision.tool_arguments or {}
            if "term" not in decision.tool_arguments and "query" not in decision.tool_arguments:
                decision.tool_arguments["term"] = text
        if decision.route not in {"tool", "ferias", "capabilities"} and "totvs" in normalized:
            decision.route = "totvs"
            decision.should_use_tool = True
            decision.tool_name = "consultar_totvs"
            decision.tool_arguments = decision.tool_arguments or {}
            if "term" not in decision.tool_arguments and "query" not in decision.tool_arguments:
                decision.tool_arguments["term"] = text
        return decision

    def _build_clarification_message(self, normalized: str) -> str:
        if not normalized:
            return "Pode me dizer o que voce quer consultar?"
        tokens = normalized.split()
        has_context = any(
            keyword in normalized
            for keyword in (
                "totvs",
                "gestor",
                "ativo",
                "ativos",
                "device",
                "devices",
                "equipamento",
                "equipamentos",
                "dados",
                "ficha",
                "email",
                "login",
                "departamento",
                "vpn",
                "ad",
                "documentacao",
                "documentação",
                "api",
            )
        )
        if len(tokens) <= 2 and not has_context:
            name = " ".join(token.title() for token in tokens)
            return f"Voce quer consultar dados do colaborador, gestor, TOTVS ou ativos do Ninja para {name}?"
        if normalized in {"totvs", "gestor", "ativos", "ativo", "ninja"}:
            return "Pode me dizer de qual pessoa voce quer consultar isso?"
        return ""

    def _store_pending_clarification(
        self,
        *,
        user_key: str,
        session_key: str,
        subject_text: str,
    ) -> None:
        self.session_manager.store_pending_clarification(
            user_key=user_key,
            session_key=session_key,
            subject_text=subject_text,
        )

    def _build_direct_answer_result(
        self,
        *,
        text: str,
        final_answer: str,
        user_key: str,
        session_key: str,
        model: str | None,
        route_reason: str,
        raw_router_response: str,
    ) -> dict[str, Any]:
        payload = {"model": model or self.client.model, "usage": {}}
        result = {
            "text": final_answer,
            "elapsed_seconds": payload.get("_request_elapsed_seconds"),
            "usage": payload.get("usage"),
            "model": payload.get("model") or model or self.client.model,
            "profile": "chat",
            "memories": [],
            "docs": [],
            "tool_calls": [],
            "route_reason": route_reason,
            "router_raw_response": raw_router_response,
        }
        LangConversationLog.objects.create(
            user_key=user_key,
            session_key=session_key,
            input_text=text,
            retrieved_memories_json=[],
            retrieved_docs_json=[],
            model_response_json=self._json_safe({"router_raw_response": raw_router_response}),
            tool_calls_json=[],
            final_answer=final_answer,
        )
        return result

    def answer_totvs_question(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        if not tool_result.get("success"):
            if tool_result.get("needs_confirmation"):
                self._store_pending_confirmation(
                    user_key=user_key,
                    session_key=session_key,
                    tool_name="consultar_totvs",
                    original_text=text,
                    candidates=tool_result.get("candidates") or [],
                )
                candidates = tool_result.get("candidates") or []
                lines = [tool_result.get("message") or "Confirme o colaborador:"]
                for item in candidates:
                    lines.append(f"- {item.get('nome')} | {item.get('email') or '-'} | {item.get('login_ad') or '-'}")
                text_response = "\n".join(lines)
            else:
                text_response = tool_result.get("message") or "Nao foi possivel consultar o TOTVS."
        elif tool_result.get("multiple"):
            items = tool_result.get("items") or []
            if not items:
                text_response = "Nao encontrei resultados para essa busca no TOTVS."
            else:
                found_items = [item for item in items if item.get("found")]
                missing_items = [item for item in items if not item.get("found")]
                lines = [f"🧾 Resultados TOTVS para '{tool_result.get('term', '')}' ({len(items)} encontrados na base):"]
                if found_items:
                    lines.append("Com usuario no TOTVS:")
                    for item in found_items:
                        status = item.get("totvs_status") or "-"
                        username = item.get("totvs_username") or "-"
                        lines.append(f"- {item.get('nome')}: {status} | usuario: {username}")
                if missing_items:
                    lines.append("Sem usuario no TOTVS:")
                    for item in missing_items:
                        lines.append(f"- {item.get('nome')}: NP")
                text_response = "\n".join(lines)
        else:
            colaborador = tool_result.get("colaborador") or {}
            totvs = tool_result.get("totvs") or {}
            nome = colaborador.get("nome") or tool_result.get("term") or "Colaborador"
            status = totvs.get("status") or "-"
            username = totvs.get("username") or "-"
            text_response = (
                f"🧾 Totvs - {nome}\n"
                f"STATUS: {status}\n"
                f"USUARIO: {username}"
            )

        payload = {"model": model or self.client.model, "usage": {}}
        result = {
            "text": text_response,
            "elapsed_seconds": payload.get("_request_elapsed_seconds"),
            "usage": payload.get("usage"),
            "model": payload.get("model") or model or self.client.model,
            "profile": "totvs",
            "memories": [],
            "docs": [],
            "tool_calls": [tool_result],
        }
        LangConversationLog.objects.create(
            user_key=user_key,
            session_key=session_key,
            input_text=text,
            retrieved_memories_json=[],
            retrieved_docs_json=[],
            model_response_json=self._json_safe(payload),
            tool_calls_json=self._json_safe([tool_result]),
            final_answer=text_response,
        )
        return result

    def answer_colaborador_question(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        if not tool_result.get("success"):
            if tool_result.get("needs_confirmation"):
                self._store_pending_confirmation(
                    user_key=user_key,
                    session_key=session_key,
                    tool_name="consultar_colaborador",
                    original_text=text,
                    candidates=tool_result.get("candidates") or [],
                )
                candidates = tool_result.get("candidates") or []
                lines = [tool_result.get("message") or "Confirme o colaborador:"]
                for item in candidates:
                    lines.append(f"- {item.get('nome')} | {item.get('email') or '-'} | {item.get('login_ad') or '-'}")
                text_response = "\n".join(lines)
            else:
                text_response = tool_result.get("message") or "Nao foi possivel consultar o colaborador."
        else:
            colaborador = tool_result.get("colaborador") or {}
            text_response = (
                f"👤 {colaborador.get('nome', '-')}\n"
                f"📧 Email: {colaborador.get('email') or '-'}\n"
                f"🔐 Login AD: {colaborador.get('login_ad') or '-'}\n"
                f"🏢 Departamento: {colaborador.get('departamento') or '-'}\n"
                f"👮 Gestor: {colaborador.get('gestor') or '-'}\n"
                f"🔒 VPN: {colaborador.get('status_vpn') or '-'}\n"
                f"🖥️ AD: {colaborador.get('status_ad') or '-'}"
            )
        return self._build_tool_answer_result(
            text=text,
            tool_result=tool_result,
            final_answer=text_response,
            user_key=user_key,
            session_key=session_key,
            model=model,
            profile="colaborador",
        )

    def answer_gestor_question(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        if not tool_result.get("success"):
            if tool_result.get("needs_confirmation"):
                self._store_pending_confirmation(
                    user_key=user_key,
                    session_key=session_key,
                    tool_name="consultar_gestor",
                    original_text=text,
                    candidates=tool_result.get("candidates") or [],
                )
                candidates = tool_result.get("candidates") or []
                lines = [tool_result.get("message") or "Confirme o colaborador:"]
                for item in candidates:
                    lines.append(f"- {item.get('nome')} | {item.get('email') or '-'} | {item.get('login_ad') or '-'}")
                text_response = "\n".join(lines)
            else:
                text_response = tool_result.get("message") or "Nao foi possivel consultar o gestor."
        else:
            gestor = tool_result.get("gestor") or {}
            text_response = (
                f"👤 Colaborador: {gestor.get('colaborador_nome') or '-'}\n"
                f"👮 Gestor: {gestor.get('gestor_nome') or '-'}\n"
                f"📧 Email do gestor: {gestor.get('gestor_email') or '-'}"
            )
        return self._build_tool_answer_result(
            text=text,
            tool_result=tool_result,
            final_answer=text_response,
            user_key=user_key,
            session_key=session_key,
            model=model,
            profile="gestor",
        )

    def answer_ativos_ninja_question(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        if not tool_result.get("success"):
            if tool_result.get("needs_confirmation"):
                self._store_pending_confirmation(
                    user_key=user_key,
                    session_key=session_key,
                    tool_name="consultar_ativos_ninja",
                    original_text=text,
                    candidates=tool_result.get("candidates") or [],
                )
                candidates = tool_result.get("candidates") or []
                lines = [tool_result.get("message") or "Confirme o colaborador:"]
                for item in candidates:
                    lines.append(f"- {item.get('nome')} | {item.get('email') or '-'} | {item.get('login_ad') or '-'}")
                text_response = "\n".join(lines)
            else:
                text_response = tool_result.get("message") or "Nao foi possivel consultar os ativos no Ninja."
        else:
            colaborador = tool_result.get("colaborador") or {}
            items = tool_result.get("items") or []
            if not items:
                text_response = f"🖥️ Ninja - {colaborador.get('nome') or '-'}\nNenhum ativo encontrado."
            else:
                lines = [f"🖥️ Ninja - {colaborador.get('nome') or '-'} ({len(items)} ativo(s)):"]
                for item in items:
                    lines.append(
                        f"- {item.get('hostname')}: {item.get('tipo')} | termo: {item.get('termo')}"
                    )
                text_response = "\n".join(lines)
        return self._build_tool_answer_result(
            text=text,
            tool_result=tool_result,
            final_answer=text_response,
            user_key=user_key,
            session_key=session_key,
            model=model,
            profile="ativos_ninja",
        )

    def answer_capabilities_question(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        capabilities = tool_result.get("capabilities") or []
        lines = ["Posso te ajudar com estas frentes:"]
        for group in capabilities:
            examples = group.get("examples") or []
            lines.append(f"\n{group.get('name')}:")
            for example in examples[:3]:
                lines.append(f"- {example}")
        lines.append("\nPode escrever natural, sem precisar usar comando fixo.")
        return self._build_tool_answer_result(
            text=text,
            tool_result=tool_result,
            final_answer="\n".join(lines),
            user_key=user_key,
            session_key=session_key,
            model=model,
            profile="capabilities",
        )

    def answer_ferias_question(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        if not tool_result.get("success"):
            if tool_result.get("needs_confirmation"):
                self._store_pending_confirmation(
                    user_key=user_key,
                    session_key=session_key,
                    tool_name=tool_result.get("tool") or "consultar_ferias_colaborador",
                    original_text=text,
                    candidates=tool_result.get("candidates") or [],
                )
                candidates = tool_result.get("candidates") or []
                lines = [tool_result.get("message") or "Confirme o colaborador:"]
                for item in candidates:
                    lines.append(f"- {item.get('nome')} | {item.get('email') or '-'} | {item.get('login_ad') or '-'}")
                text_response = "\n".join(lines)
            else:
                text_response = tool_result.get("message") or "Nao consegui consultar ferias agora."
        else:
            tool_name = tool_result.get("tool") or ""
            if tool_name == "consultar_ferias_colaborador":
                text_response = self._format_ferias_colaborador_answer(tool_result)
                return self._build_tool_answer_result(
                    text=text,
                    tool_result=tool_result,
                    final_answer=text_response,
                    user_key=user_key,
                    session_key=session_key,
                    model=model,
                    profile="ferias",
                )
            text_response = self._format_ferias_list_answer(tool_name, tool_result)
        return self._build_tool_answer_result(
            text=text,
            tool_result=tool_result,
            final_answer=text_response,
            user_key=user_key,
            session_key=session_key,
            model=model,
            profile="ferias",
        )

    def _format_ferias_colaborador_answer(self, tool_result: dict[str, Any]) -> str:
        if not tool_result.get("success"):
            return tool_result.get("message") or "Nao consegui consultar ferias desse colaborador."
        ferias = tool_result.get("ferias") or {}
        nome = (tool_result.get("colaborador") or {}).get("nome") or ferias.get("nome") or tool_result.get("term") or "Colaborador"
        saida = self._format_date_br(ferias.get("data_saida"))
        retorno = self._format_date_br(ferias.get("data_retorno"))
        direction = tool_result.get("direction")
        if direction == "retorno":
            return f"{nome} volta de ferias em {retorno}.\nSaida: {saida}"
        if direction == "saida":
            return f"{nome} sai de ferias em {saida}.\nRetorno: {retorno}"
        return f"{nome}\nSaida de ferias: {saida}\nRetorno: {retorno}"

    def _format_ferias_list_answer(self, tool_name: str, tool_result: dict[str, Any]) -> str:
        titles = {
            "listar_saidas_ferias": "Saidas de ferias",
            "listar_retornos_ferias": "Retornos de ferias",
            "listar_ausentes_ferias": "Em ferias",
        }
        title = titles.get(tool_name, "Ferias")
        scope = self._format_ferias_scope(tool_result)
        qualifiers = []
        if tool_result.get("department"):
            qualifiers.append(f"departamento {tool_result['department']}")
        if tool_result.get("manager"):
            qualifiers.append(f"gestor {tool_result['manager']}")
        if tool_result.get("remaining_from"):
            qualifiers.append(f"somente a partir de {self._format_date_br(tool_result.get('remaining_from'))}")
        if tool_name == "listar_retornos_ferias" and tool_result.get("saida_periodo_anterior"):
            qualifiers.append(str(tool_result.get("saida_periodo_anterior")))

        qualifier_suffix = f" | {' | '.join(qualifiers)}" if qualifiers else ""
        items = tool_result.get("items") or []
        if not items:
            return f"{title} {scope}{qualifier_suffix}: nenhum registro encontrado."

        lines = [f"{title} {scope}{qualifier_suffix} ({len(items)} pessoa(s)):"]
        for item in items[:20]:
            lines.append(f"- {item.get('nome')} | {item.get('departamento') or '-'}")
        if len(items) > 20:
            lines.append(f"... e mais {len(items) - 20} pessoa(s).")
        return "\n".join(lines)

    def _format_ferias_scope(self, tool_result: dict[str, Any]) -> str:
        mode = tool_result.get("mode")
        if mode == "date":
            return f"em {self._format_date_br(tool_result.get('date'))}"
        if mode == "week":
            return f"na semana de {self._format_date_br(tool_result.get('date_from'))} a {self._format_date_br(tool_result.get('date_to'))}"
        if mode == "range":
            return f"de {self._format_date_br(tool_result.get('date_from'))} a {self._format_date_br(tool_result.get('date_to'))}"
        if mode == "month_range":
            return f"em {int(tool_result.get('month') or 0):02d}/{tool_result.get('year') or '-'}"
        return "no periodo informado"

    def _format_date_br(self, value: Any) -> str:
        if hasattr(value, "strftime"):
            return value.strftime("%d/%m/%Y")
        if isinstance(value, str) and len(value) >= 10:
            try:
                return datetime.fromisoformat(value[:10]).strftime("%d/%m/%Y")
            except ValueError:
                return value
        return str(value or "-")

    def answer_tool_result(
        self,
        *,
        text: str,
        tool_name: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        if tool_result.get("needs_confirmation") and tool_result.get("candidates"):
            self._store_pending_confirmation(
                user_key=user_key,
                session_key=session_key,
                tool_name=tool_name,
                original_text=text,
                candidates=tool_result.get("candidates") or [],
            )
            candidates = tool_result.get("candidates") or []
            lines = [tool_result.get("message") or "Confirme o item correto:"]
            for item in candidates:
                lines.append(f"- {item.get('nome')} | {item.get('email') or '-'} | {item.get('login_ad') or '-'}")
            return self._build_tool_answer_result(
                text=text,
                tool_result=tool_result,
                final_answer="\n".join(lines),
                user_key=user_key,
                session_key=session_key,
                model=model,
                profile="tool",
            )

        if tool_result.get("needs_confirmation") and tool_result.get("confirmation_kind") == "action":
            self._store_pending_action_confirmation(
                user_key=user_key,
                session_key=session_key,
                tool_name=tool_name,
                original_text=text,
                arguments=tool_result.get("pending_arguments") or {"query": text},
            )
            return self._build_tool_answer_result(
                text=text,
                tool_result=tool_result,
                final_answer=tool_result.get("message") or "Confirme a acao para continuar.",
                user_key=user_key,
                session_key=session_key,
                model=model,
                profile="tool",
            )

        if tool_result.get("needs_auth"):
            pending_arguments = {
                "query": text,
                "original_text": text,
                "term": tool_result.get("term") or text,
                "auth_session_id": tool_result.get("auth_session_id") or "",
            }
            if pending_arguments["auth_session_id"]:
                from apps.docusign.services import DocuSignAuthSessionManager
                DocuSignAuthSessionManager().attach_resume_context(
                    pending_arguments["auth_session_id"],
                    user_key=user_key,
                    session_key=session_key,
                )
            self._store_pending_external_auth(
                user_key=user_key,
                session_key=session_key,
                tool_name=tool_name,
                original_text=text,
                arguments=pending_arguments,
            )
            return self._build_tool_answer_result(
                text=text,
                tool_result=tool_result,
                final_answer=self._format_docusign_answer(tool_result),
                user_key=user_key,
                session_key=session_key,
                model=model,
                profile="tool",
            )

        formatters = {
            "listar_capacidades": self._format_capabilities_answer,
            "resumir_ferias_periodo": self._format_resumo_ferias_answer,
            "prever_acoes_block": self._format_prever_acoes_block_answer,
            "consultar_ultima_sincronizacao": self._format_ultima_sincronizacao_answer,
            "listar_fila_final_block": self._format_fila_final_block_answer,
            "listar_agenda_tasks": self._format_agenda_tasks_answer,
            "consultar_logs_block": self._format_logs_block_answer,
            "gerar_dashboard_ferias": self._format_dashboard_answer,
            "consultar_docusign_termo": self._format_docusign_answer,
            "consultar_status_entrega_envio_docusign": self._format_status_entrega_envio_docusign_answer,
            "ler_documento": self._format_documento_answer,
            "escrever_documento": self._format_documento_answer,
            "criar_documento": self._format_documento_answer,
            "gerar_termo_comodato": self._format_documento_answer,
            "registrar_chegada_kanbanize": self._format_message_only_answer,
            "listar_templates_documento": self._format_documento_answer,
            "normalizar_ativo": self._format_documento_answer,
            "adiar_alerta_kanbanize": self._format_message_only_answer,
            "consultar_alertas_kanbanize": self._format_alertas_kanbanize_answer,
            "consultar_aguardando_ativo_kanbanize": self._format_aguardando_ativo_kanbanize_answer,
            "consultar_entrega_envio_kanbanize": self._format_entrega_envio_kanbanize_answer,
            "sincronizar_planilha": self._format_action_result_answer,
            "executar_verificacao_operacional": self._format_action_result_answer,
            "executar_fila_final_block": self._format_action_result_answer,
            "alterar_status_totvs": self._format_alterar_totvs_answer,
            "validar_termo_comodato": self._format_documento_answer,
        }
        formatter = formatters.get(tool_name)
        if formatter is None:
            final_answer = tool_result.get("message") or "Tool executada."
        else:
            final_answer = formatter(tool_result)
        return self._build_tool_answer_result(
            text=text,
            tool_result=tool_result,
            final_answer=final_answer,
            user_key=user_key,
            session_key=session_key,
            model=model,
            profile="tool",
        )

    def _build_tool_answer_result(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        final_answer: str,
        user_key: str,
        session_key: str,
        model: str | None,
        profile: str,
    ) -> dict[str, Any]:
        payload = {"model": model or self.client.model, "usage": {}}
        safe_tool_result = self._json_safe(tool_result)
        result = {
            "text": final_answer,
            "elapsed_seconds": payload.get("_request_elapsed_seconds"),
            "usage": payload.get("usage"),
            "model": payload.get("model") or model or self.client.model,
            "profile": profile,
            "memories": [],
            "docs": [],
            "tool_calls": [safe_tool_result],
        }
        LangConversationLog.objects.create(
            user_key=user_key,
            session_key=session_key,
            input_text=text,
            retrieved_memories_json=[],
            retrieved_docs_json=[],
            model_response_json=self._json_safe(payload),
            tool_calls_json=[safe_tool_result],
            final_answer=final_answer,
        )
        return result

    def _format_capabilities_answer(self, tool_result: dict[str, Any]) -> str:
        return format_capabilities_answer(tool_result)

    def _format_resumo_ferias_answer(self, tool_result: dict[str, Any]) -> str:
        return format_resumo_ferias_answer(tool_result)

    def _format_prever_acoes_block_answer(self, tool_result: dict[str, Any]) -> str:
        return format_prever_acoes_block_answer(tool_result)

    def _format_ultima_sincronizacao_answer(self, tool_result: dict[str, Any]) -> str:
        return format_ultima_sincronizacao_answer(tool_result)

    def _format_fila_final_block_answer(self, tool_result: dict[str, Any]) -> str:
        return format_fila_final_block_answer(tool_result)

    def _format_agenda_tasks_answer(self, tool_result: dict[str, Any]) -> str:
        return format_agenda_tasks_answer(tool_result)

    def _format_logs_block_answer(self, tool_result: dict[str, Any]) -> str:
        return format_logs_block_answer(tool_result)

    def _format_dashboard_answer(self, tool_result: dict[str, Any]) -> str:
        return format_dashboard_answer(tool_result)

    def _format_docusign_answer(self, tool_result: dict[str, Any]) -> str:
        return format_docusign_answer(tool_result)

    def _format_documento_answer(self, tool_result: dict[str, Any]) -> str:
        return format_documento_answer(tool_result)

    def _format_alertas_kanbanize_answer(self, tool_result: dict[str, Any]) -> str:
        return format_alertas_kanbanize_answer(tool_result)

    def _format_aguardando_ativo_kanbanize_answer(self, tool_result: dict[str, Any]) -> str:
        return format_aguardando_ativo_kanbanize_answer(tool_result)

    def _format_entrega_envio_kanbanize_answer(self, tool_result: dict[str, Any]) -> str:
        return format_entrega_envio_kanbanize_answer(tool_result)

    def _format_status_entrega_envio_docusign_answer(self, tool_result: dict[str, Any]) -> str:
        return format_status_entrega_envio_docusign_answer(tool_result)

    def _format_action_result_answer(self, tool_result: dict[str, Any]) -> str:
        return format_action_result_answer(tool_result)

    def _format_alterar_totvs_answer(self, tool_result: dict[str, Any]) -> str:
        return format_alterar_totvs_answer(tool_result)

    def _format_message_only_answer(self, tool_result: dict[str, Any]) -> str:
        return format_message_only_answer(tool_result)

    def answer_memory_question(
        self,
        *,
        text: str,
        tool_result: dict[str, Any],
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = 180,
    ) -> dict[str, Any]:
        items = tool_result.get("items") or []
        if not items:
            text_response = "Nao encontrei memoria relevante para essa pergunta."
        else:
            lines = ["Encontrei estas memorias relevantes:"]
            for item in items[:3]:
                lines.append(f"- [{item['category']}] {item['content']}")
            text_response = "\n".join(lines)

        payload = {"model": model or self.client.model, "usage": {}}
        result = {
            "text": text_response,
            "elapsed_seconds": payload.get("_request_elapsed_seconds"),
            "usage": payload.get("usage"),
            "model": payload.get("model") or model or self.client.model,
            "profile": "memory",
            "memories": items,
            "docs": [],
            "tool_calls": [tool_result],
        }
        LangConversationLog.objects.create(
            user_key=user_key,
            session_key=session_key,
            input_text=text,
            retrieved_memories_json=self._json_safe(items),
            retrieved_docs_json=[],
            model_response_json=self._json_safe(payload),
            tool_calls_json=self._json_safe([tool_result]),
            final_answer=text_response,
        )
        return result

    def answer_docs_question(
        self,
        *,
        text: str,
        user_key: str = "terminal",
        session_key: str = "",
        model: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = 220,
        use_model: bool = False,
    ) -> dict[str, Any]:
        rag_context = self.rag_agent.retrieve_context(
            query=text,
            user_key=user_key,
            session_key=session_key,
            include_docs=True,
            memory_top_k=2,
            doc_top_k=3,
        )
        docs = list(rag_context.docs)
        memories = rag_context.memories

        if not docs:
            return self._ask_with_optional_context(
                text=text,
                user_key=user_key,
                session_key=session_key,
                system_prompt=(
                    "Se nao houver documentacao local suficiente, responda de forma cautelosa e diga que faltou base local."
                ),
                profile="normal",
                direct=True,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                include_docs=False,
            )

        if use_model:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Voce esta respondendo perguntas sobre documentacao tecnica local. "
                        "Responda apenas com base nos trechos fornecidos abaixo. "
                        "Se a informacao estiver nos trechos, responda diretamente sem ressalvas. "
                        "Se a resposta nao estiver nos trechos, diga isso claramente. "
                        "Seja objetivo e pratico. "
                        "No fim, inclua uma linha 'Fontes:' com os nomes das fontes usadas."
                    ),
                }
            ]
            if memories:
                messages.append(
                    {
                        "role": "system",
                        "content": "Memorias relevantes:\n" + "\n".join(
                            f"- [{item['category']}] {item['content']}" for item in memories
                        ),
                    }
                )
            # Limita a 5 docs (ChromaDB já vem primeiro por design)
            top_docs = docs[:5]
            messages.append(
                {
                    "role": "system",
                    "content": "Trechos encontrados:\n" + "\n".join(
                        f"- Fonte: {item['source']}\nTrecho: {item['text'][:600]}"
                        for item in top_docs
                    ),
                }
            )
            messages.append({"role": "user", "content": text})

            try:
                payload = self.client.chat_with_options(
                    messages,
                    model=model,
                    temperature=temperature,
                    max_tokens=max_tokens or 260,
                    enable_thinking=False,
                    reasoning_effort="none",
                )
                text_response = self._message_text(payload)
            except Exception:
                text_response = self._build_docs_fallback_answer(text, docs)
                payload = {"model": model or self.client.model, "usage": {}}
        else:
            text_response = self._build_docs_fallback_answer(text, docs)
            payload = {"model": model or self.client.model, "usage": {}}

        result = {
            "text": text_response,
            "elapsed_seconds": payload.get("_request_elapsed_seconds"),
            "usage": payload.get("usage"),
            "model": payload.get("model") or model or self.client.model,
            "profile": "docs",
            "memories": memories,
            "docs": docs,
            "tool_calls": [{"tool": "search_docs", "count": len(docs), "query": text}],
        }
        LangConversationLog.objects.create(
            user_key=user_key,
            session_key=session_key,
            input_text=text,
            retrieved_memories_json=self._json_safe(memories),
            retrieved_docs_json=self._json_safe(docs),
            model_response_json=self._json_safe(payload),
            tool_calls_json=result["tool_calls"],
            final_answer=text_response,
        )
        return result

    def _build_docs_fallback_answer(self, text: str, docs: list[dict]) -> str:
        lines = ["Base local encontrada para essa pergunta:"]
        for item in docs[:3]:
            snippet = " ".join(item["text"][:260].strip().split())
            lines.append(f"- {snippet}")
        lines.append("Fontes: " + ", ".join(item["source"] for item in docs[:3]))
        return "\n".join(lines)

    def _ask_with_optional_context(
        self,
        *,
        text: str,
        user_key: str,
        session_key: str,
        system_prompt: str | None,
        profile: str,
        direct: bool,
        model: str | None,
        temperature: float,
        max_tokens: int | None,
        include_docs: bool,
    ) -> dict[str, Any]:
        rag_context = self.rag_agent.retrieve_context(
            query=text,
            user_key=user_key,
            session_key=session_key,
            include_docs=include_docs,
            memory_top_k=2,
            doc_top_k=2,
        )
        memories = rag_context.memories
        docs = rag_context.docs

        messages = []
        final_system_prompt = build_system_prompt(
            user_system_prompt=system_prompt,
            profile=profile,
            direct=direct,
        )
        if final_system_prompt:
            messages.append({"role": "system", "content": final_system_prompt})
        messages.extend(rag_context.as_messages())
        messages.append({"role": "user", "content": text})
        try:
            payload = self.client.chat_with_options(
                messages,
                model=model,
                temperature=temperature,
                max_tokens=self._default_max_tokens(profile=profile, direct=direct, max_tokens=max_tokens),
                enable_thinking=self._should_enable_thinking(profile=profile, direct=direct),
                reasoning_effort=self._reasoning_effort(profile=profile, direct=direct),
            )
        except LMStudioClientError:
            if include_docs:
                return self._ask_with_optional_context(
                    text=text,
                    user_key=user_key,
                    session_key=session_key,
                    system_prompt=system_prompt,
                    profile=profile,
                    direct=direct,
                    model=model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    include_docs=False,
                )
            raise
        try:
            text_response = self._message_text(payload)
        except (KeyError, IndexError, AttributeError, TypeError) as exc:
            raise RuntimeError("Resposta invalida recebida do modelo.") from exc

        result = {
            "text": text_response,
            "elapsed_seconds": payload.get("_request_elapsed_seconds"),
            "usage": payload.get("usage"),
            "model": payload.get("model") or model or self.client.model,
            "profile": profile,
            "memories": memories,
            "docs": docs,
            "tool_calls": [],
        }
        LangConversationLog.objects.create(
            user_key=user_key,
            session_key=session_key,
            input_text=text,
            retrieved_memories_json=self._json_safe(memories),
            retrieved_docs_json=self._json_safe(docs),
            model_response_json=self._json_safe(payload),
            tool_calls_json=[],
            final_answer=text_response,
        )
        return result

    def _message_text(self, payload: dict[str, Any]) -> str:
        message = payload["choices"][0]["message"]
        return str(message.get("content") or message.get("reasoning_content") or "").strip()

    def _default_max_tokens(self, *, profile: str, direct: bool, max_tokens: int | None) -> int | None:
        if max_tokens is not None:
            return max_tokens
        if direct or profile == "fast":
            return 140
        if profile == "thinking":
            return None
        return 280

    def _should_enable_thinking(self, *, profile: str, direct: bool) -> bool:
        return profile == "thinking" and not direct

    def _reasoning_effort(self, *, profile: str, direct: bool) -> str:
        return "medium" if self._should_enable_thinking(profile=profile, direct=direct) else "none"

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): self._json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._json_safe(item) for item in value]
        if isinstance(value, tuple):
            return [self._json_safe(item) for item in value]
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if hasattr(value, "pk"):
            return str(value)
        return value

    def _store_pending_confirmation(
        self,
        *,
        user_key: str,
        session_key: str,
        tool_name: str,
        original_text: str,
        candidates: list[dict[str, Any]],
    ) -> None:
        self.session_manager.store_pending_confirmation(
            user_key=user_key,
            session_key=session_key,
            tool_name=tool_name,
            original_text=original_text,
            candidates=self._json_safe(candidates),
        )

    def _store_pending_action_confirmation(
        self,
        *,
        user_key: str,
        session_key: str,
        tool_name: str,
        original_text: str,
        arguments: dict[str, Any],
    ) -> None:
        self.session_manager.store_pending_action_confirmation(
            user_key=user_key,
            session_key=session_key,
            tool_name=tool_name,
            original_text=original_text,
            arguments=self._json_safe(arguments),
        )

    def _store_pending_external_auth(
        self,
        *,
        user_key: str,
        session_key: str,
        tool_name: str,
        original_text: str,
        arguments: dict[str, Any],
    ) -> None:
        self.session_manager.store_pending_external_auth(
            user_key=user_key,
            session_key=session_key,
            tool_name=tool_name,
            original_text=original_text,
            arguments=self._json_safe(arguments),
        )

    def resume_external_auth_session(self, *, auth_session_id: str, user_key: str, session_key: str) -> dict[str, Any] | None:
        state = (
            LangSessionState.objects.filter(
                user_key=user_key,
                session_key=session_key,
                is_active=True,
                pending_tool="__external_auth__",
            )
            .order_by("-updated_at")
            .first()
        )
        if not state:
            return None

        pending = dict(state.pending_arguments_json or {})
        tool_name = str(pending.get("tool_name") or "")
        tool_arguments = dict(pending.get("tool_arguments") or {})
        if str(tool_arguments.get("auth_session_id") or "") != auth_session_id:
            return None

        state.is_active = False
        state.save(update_fields=["is_active", "updated_at"])
        tool_arguments.pop("auth_session_id", None)
        tool_result = self.tool_registry.run(
            tool_name,
            tool_arguments,
            context=ToolContext(user_key=user_key, session_key=session_key),
        )
        return self.answer_tool_result(
            text=state.prompt_text or tool_arguments.get("original_text") or "",
            tool_name=tool_name,
            tool_result=tool_result,
            user_key=user_key,
            session_key=session_key,
            model=None,
        )

    def _resume_pending_confirmation(
        self,
        *,
        text: str,
        user_key: str,
        session_key: str,
    ) -> dict[str, Any] | None:
        state = (
            LangSessionState.objects.filter(
                user_key=user_key,
                session_key=session_key,
                is_active=True,
            )
            .order_by("-updated_at")
            .first()
        )
        if not state or not state.pending_tool:
            return None

        if state.pending_tool == "__external_auth__":
            normalized = " ".join((text or "").strip().lower().split())
            if normalized in {"nao", "não", "cancelar", "cancela"}:
                state.is_active = False
                state.save(update_fields=["is_active", "updated_at"])
                return self._build_direct_answer_result(
                    text=state.prompt_text or text,
                    final_answer="Fluxo de autenticacao cancelado.",
                    user_key=user_key,
                    session_key=session_key,
                    model=None,
                    route_reason="Autenticacao externa cancelada pelo usuario.",
                    raw_router_response="",
                )
            if normalized not in {"feito", "pronto", "loguei", "ja foi", "já foi"}:
                return None

            pending = dict(state.pending_arguments_json or {})
            tool_name = str(pending.get("tool_name") or "")
            tool_arguments = dict(pending.get("tool_arguments") or {})
            auth_session_id = str(tool_arguments.pop("auth_session_id", "") or "")
            if not auth_session_id:
                state.is_active = False
                state.save(update_fields=["is_active", "updated_at"])
                return self._build_direct_answer_result(
                    text=state.prompt_text or text,
                    final_answer="Nao encontrei a sessao de autenticacao pendente do DocuSign.",
                    user_key=user_key,
                    session_key=session_key,
                    model=None,
                    route_reason="Sessao de autenticacao externa sem identificador.",
                    raw_router_response="",
                )

            from apps.docusign.services import DocuSignAuthSessionManager
            try:
                DocuSignAuthSessionManager().finalize(auth_session_id)
            except Exception as exc:
                return self._build_direct_answer_result(
                    text=state.prompt_text or text,
                    final_answer=(
                        "Ainda nao consegui salvar a nova sessao do DocuSign. "
                        f"Abra o link, conclua o login e responda Feito novamente. Detalhe: {exc}"
                    ),
                    user_key=user_key,
                    session_key=session_key,
                    model=None,
                    route_reason="Falha ao finalizar autenticacao externa.",
                    raw_router_response="",
                )

            state.is_active = False
            state.save(update_fields=["is_active", "updated_at"])
            tool_result = self.tool_registry.run(
                tool_name,
                tool_arguments,
                context=ToolContext(user_key=user_key, session_key=session_key),
            )
            return self.answer_tool_result(
                text=state.prompt_text or text,
                tool_name=tool_name,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )

        if not (state.pending_candidates_json or []):
            normalized = " ".join((text or "").strip().lower().split())
            if normalized in {"nao", "não", "cancelar", "cancela"}:
                state.is_active = False
                state.save(update_fields=["is_active", "updated_at"])
                return self._build_direct_answer_result(
                    text=state.prompt_text or text,
                    final_answer="Acao cancelada.",
                    user_key=user_key,
                    session_key=session_key,
                    model=None,
                    route_reason="Confirmacao negada pelo usuario.",
                    raw_router_response="",
                )
            if normalized not in {"sim", "confirmar", "confirmo", "ok", "pode executar"}:
                return None
            state.is_active = False
            state.save(update_fields=["is_active", "updated_at"])
            tool_arguments = dict(state.pending_arguments_json or {})
            tool_arguments["confirmed"] = True
            tool_arguments.setdefault("original_text", state.prompt_text or text)
            tool_result = self.tool_registry.run(
                state.pending_tool,
                tool_arguments,
                context=ToolContext(user_key=user_key, session_key=session_key),
            )
            return self.answer_tool_result(
                text=state.prompt_text or text,
                tool_name=state.pending_tool,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )

        if self._is_new_request_during_confirmation(text=text, pending_tool=state.pending_tool):
            state.is_active = False
            state.save(update_fields=["is_active", "updated_at"])
            return None

        candidate = self._match_confirmation_candidate(text, state.pending_candidates_json or [])
        if candidate is None:
            return None

        state.is_active = False
        state.save(update_fields=["is_active", "updated_at"])

        tool_arguments = dict(state.pending_arguments_json or {})
        tool_arguments["term"] = candidate.get("nome") or text
        tool_arguments["original_text"] = state.prompt_text or text
        tool_result = self.tool_registry.run(
            state.pending_tool,
            tool_arguments,
            context=ToolContext(user_key=user_key, session_key=session_key),
        )

        if state.pending_tool == "consultar_colaborador":
            return self.answer_colaborador_question(
                text=state.prompt_text or text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        if state.pending_tool == "consultar_gestor":
            return self.answer_gestor_question(
                text=state.prompt_text or text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        if state.pending_tool == "consultar_totvs":
            return self.answer_totvs_question(
                text=state.prompt_text or text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        if state.pending_tool == "consultar_ativos_ninja":
            return self.answer_ativos_ninja_question(
                text=state.prompt_text or text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        if state.pending_tool == "consultar_ferias_colaborador":
            return self.answer_ferias_question(
                text=state.prompt_text or text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        return self.answer_tool_result(
            text=state.prompt_text or text,
            tool_name=state.pending_tool,
            tool_result=tool_result,
            user_key=user_key,
            session_key=session_key,
            model=None,
        )

    def _resume_pending_clarification(
        self,
        *,
        text: str,
        user_key: str,
        session_key: str,
    ) -> dict[str, Any] | None:
        state = (
            LangSessionState.objects.filter(
                user_key=user_key,
                session_key=session_key,
                is_active=True,
                pending_tool="clarify_intent",
            )
            .order_by("-updated_at")
            .first()
        )
        if not state:
            return None

        normalized = " ".join((text or "").strip().lower().split())
        intent_map = {
            "totvs": "consultar_totvs",
            "gestor": "consultar_gestor",
            "ativo": "consultar_ativos_ninja",
            "ativos": "consultar_ativos_ninja",
            "device": "consultar_ativos_ninja",
            "devices": "consultar_ativos_ninja",
            "ninja": "consultar_ativos_ninja",
            "colaborador": "consultar_colaborador",
            "dados": "consultar_colaborador",
            "ficha": "consultar_colaborador",
        }
        chosen_tool = ""
        for keyword, tool_name in intent_map.items():
            if keyword in normalized:
                chosen_tool = tool_name
                break
        if not chosen_tool:
            return None

        state.is_active = False
        state.save(update_fields=["is_active", "updated_at"])

        subject_text = str((state.pending_arguments_json or {}).get("subject_text") or state.prompt_text or "").strip()
        tool_result = self.tool_registry.run(
            chosen_tool,
            {"term": subject_text, "original_text": subject_text},
            context=ToolContext(user_key=user_key, session_key=session_key),
        )

        if chosen_tool == "consultar_colaborador":
            return self.answer_colaborador_question(
                text=subject_text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        if chosen_tool == "consultar_gestor":
            return self.answer_gestor_question(
                text=subject_text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        if chosen_tool == "consultar_ativos_ninja":
            return self.answer_ativos_ninja_question(
                text=subject_text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        if chosen_tool == "consultar_totvs":
            return self.answer_totvs_question(
                text=subject_text,
                tool_result=tool_result,
                user_key=user_key,
                session_key=session_key,
                model=None,
            )
        return None

    def _match_confirmation_candidate(self, text: str, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
        return self.session_manager.match_confirmation_candidate(text, candidates)

    def _is_new_request_during_confirmation(self, *, text: str, pending_tool: str) -> bool:
        normalized = " ".join((text or "").strip().lower().split())
        if not normalized:
            return False

        decision = self.intent_router.decide(text)
        if decision.should_use_tool and decision.tool_name and decision.confidence >= 0.85:
            return decision.tool_name != pending_tool or "?" in text

        new_request_markers = (
            "quando ",
            "quem ",
            "qual ",
            "quais ",
            "como ",
            "crie ",
            "criar ",
            "gere ",
            "gerar ",
            "bloquear ",
            "desbloquear ",
            "status ",
            "totvs",
            "ferias",
            "férias",
            "termo",
        )
        return "?" in text and any(marker in normalized for marker in new_request_markers)
