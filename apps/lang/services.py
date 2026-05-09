from __future__ import annotations

from datetime import date, datetime
from typing import Any

from apps.lang.intent_router import IntentRouter
from apps.lang.knowledge_base import KnowledgeBase
from apps.lang.memory_service import MemoryService
from apps.lang.model_router import ModelRouter
from apps.lang.models import LangConversationLog, LangSessionState
from apps.lang.prompts import build_system_prompt
from apps.lang.rag_agent import RagAgent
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
            knowledge_base=self.knowledge_base,
        )
        self.intent_router = IntentRouter(self.knowledge_base)
        self.tool_registry = ToolRegistry()
        self.model_router = ModelRouter(self.client)

    def ask(self, text: str, *, system_prompt: str | None = None) -> str:
        result = self.ask_with_metadata(text, system_prompt=system_prompt)
        return result["text"]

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
        from apps.lang.langgraph_service import LangGraphService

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
            decision.tool_arguments = decision.tool_arguments or {"term": text}
            decision.tool_arguments.setdefault("term", text)
            decision.reason = decision.reason or "Pergunta pede dados completos de colaborador."
        if decision.route not in {"tool", "ferias", "capabilities"} and "gestor" in normalized:
            decision.route = "gestor"
            decision.should_use_tool = True
            decision.tool_name = "consultar_gestor"
            decision.tool_arguments = decision.tool_arguments or {"term": text}
            decision.tool_arguments.setdefault("term", text)
        if decision.route not in {"tool", "ferias", "capabilities"} and "totvs" in normalized:
            decision.route = "totvs"
            decision.should_use_tool = True
            decision.tool_name = "consultar_totvs"
            decision.tool_arguments = decision.tool_arguments or {"term": text}
            decision.tool_arguments.setdefault("term", text)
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
        LangSessionState.objects.update_or_create(
            user_key=user_key,
            session_key=session_key,
            is_active=True,
            defaults={
                "pending_tool": "clarify_intent",
                "pending_arguments_json": {"subject_text": subject_text},
                "pending_candidates_json": [],
                "prompt_text": subject_text,
            },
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
            text_response = tool_result.get("message") or "Nao consegui consultar ferias agora."
        else:
            tool_name = tool_result.get("tool") or ""
            if tool_result.get("mode") == "month":
                date_label = f"{int(tool_result.get('month') or 0):02d}/{tool_result.get('year') or '-'}"
            else:
                reference_date = tool_result.get("date")
                date_label = reference_date.strftime("%d/%m/%Y") if hasattr(reference_date, "strftime") else str(reference_date or "-")
            titles = {
                "listar_saidas_ferias": "Saidas de ferias",
                "listar_retornos_ferias": "Retornos de ferias",
                "listar_ausentes_ferias": "Em ferias",
            }
            title = titles.get(tool_name, "Ferias")
            items = tool_result.get("items") or []
            if not items:
                text_response = f"{title} em {date_label}: nenhum registro encontrado."
            else:
                lines = [f"{title} em {date_label} ({len(items)} pessoa(s)):"]
                for item in items[:20]:
                    lines.append(f"- {item.get('nome')} | {item.get('departamento') or '-'}")
                if len(items) > 20:
                    lines.append(f"... e mais {len(items) - 20} pessoa(s).")
                text_response = "\n".join(lines)
        return self._build_tool_answer_result(
            text=text,
            tool_result=tool_result,
            final_answer=text_response,
            user_key=user_key,
            session_key=session_key,
            model=model,
            profile="ferias",
        )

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
                arguments={"query": text},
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
            "registrar_chegada_kanbanize": self._format_message_only_answer,
            "adiar_alerta_kanbanize": self._format_message_only_answer,
            "consultar_alertas_kanbanize": self._format_alertas_kanbanize_answer,
            "sincronizar_planilha": self._format_action_result_answer,
            "executar_verificacao_operacional": self._format_action_result_answer,
            "executar_fila_final_block": self._format_action_result_answer,
            "alterar_status_totvs": self._format_alterar_totvs_answer,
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
        capabilities = tool_result.get("capabilities") or []
        tool_count = int(tool_result.get("tool_count") or 0)
        confirmation_tools = tool_result.get("confirmation_tools") or []
        lines = [f"Posso te ajudar com {tool_count} capacidades organizadas por frentes:"]
        for group in capabilities:
            group_name = group.get("name") or "Geral"
            tools = group.get("tools") or []
            confirmation_count = int(group.get("requires_confirmation_count") or 0)
            suffix = ""
            if confirmation_count:
                suffix = f" ({confirmation_count} acao(oes) com confirmacao)"
            lines.append(f"\n{group_name} [{len(tools)}]{suffix}:")
            for example in (group.get("examples") or [])[:3]:
                lines.append(f"- {example}")
        if confirmation_tools:
            lines.append("")
            lines.append("Acoes sensiveis pedem confirmacao antes de executar.")
        lines.append("\nPode escrever natural, sem comando fixo.")
        return "\n".join(lines)

    def _format_resumo_ferias_answer(self, tool_result: dict[str, Any]) -> str:
        summary = tool_result.get("summary") or {}
        department = tool_result.get("department_impact") or {}
        month = tool_result.get("month")
        year = tool_result.get("year")
        lines = [
            f"Resumo de ferias {month:02d}/{year}:",
            f"- Total que saiu: {summary.get('total_saiu', 0)}",
            f"- Ja voltou: {summary.get('ja_voltou', 0)}",
            f"- Ainda fora: {summary.get('ainda_fora', 0)}",
        ]
        labels = department.get("labels") or []
        values = department.get("values") or []
        if labels and values:
            lines.append("")
            lines.append("Impacto por departamento:")
            for label, value in list(zip(labels, values))[:5]:
                lines.append(f"- {label}: {value}")
        return "\n".join(lines)

    def _format_prever_acoes_block_answer(self, tool_result: dict[str, Any]) -> str:
        summary = tool_result.get("summary") or {}
        rows = tool_result.get("rows") or []
        if tool_result.get("period_type") == "month":
            title = f"Previsao do block para {tool_result.get('month'):02d}/{tool_result.get('year')}:"
        else:
            reference_date = tool_result.get("reference_date")
            label = reference_date.strftime("%d/%m/%Y") if hasattr(reference_date, "strftime") else "-"
            title = f"Previsao do block para {label}:"
        lines = [
            title,
            f"- Bloquear: {summary.get('bloquear', 0)}",
            f"- Desbloquear: {summary.get('desbloquear', 0)}",
            f"- Ignorar: {summary.get('ignorar', 0)}",
            f"- Total: {summary.get('total', 0)}",
        ]
        if rows:
            lines.append("")
            lines.append("Primeiros itens:")
            for item in rows[:15]:
                lines.append(
                    f"- {item.get('acao_prevista')} | {item.get('colaborador')} | {item.get('motivo')}"
                )
        return "\n".join(lines)

    def _format_ultima_sincronizacao_answer(self, tool_result: dict[str, Any]) -> str:
        sync = tool_result.get("sync")
        verification = tool_result.get("verification")
        bloqueados = tool_result.get("bloqueados") or []
        desbloqueados = tool_result.get("desbloqueados") or []
        erros = tool_result.get("erros") or []
        lines = ["Ultima sincronizacao:"]
        if sync:
            lines.append(f"- Planilha: {sync.created_at.strftime('%d/%m/%Y %H:%M')}")
            lines.append(f"- Status sync: {sync.status}")
            lines.append(f"- Resumo sync: {sync.mensagem or '-'}")
        else:
            lines.append("- Planilha: nenhuma sincronizacao encontrada")
        if verification:
            lines.append(f"- Verificacao operacional: {verification.started_at.strftime('%d/%m/%Y %H:%M')}")
            lines.append(f"- Status verificacao: {verification.status}")
            lines.append(f"- Resumo verificacao: {verification.summary_message or '-'}")
        else:
            lines.append("- Verificacao operacional: nenhuma encontrada")
        lines.append(f"- Bloqueados hoje: {len(bloqueados)}")
        lines.append(f"- Desbloqueados hoje: {len(desbloqueados)}")
        if erros:
            lines.append(f"- Erros: {len(erros)}")
            for detail in erros[:5]:
                lines.append(f"  {detail}")
        else:
            lines.append("- Erros: nenhum")
        return "\n".join(lines)

    def _format_fila_final_block_answer(self, tool_result: dict[str, Any]) -> str:
        if not tool_result.get("run"):
            return "Nenhuma verificacao operacional encontrada. Rode a verificacao primeiro."
        summary = tool_result.get("summary") or {}
        items = tool_result.get("lista_final") or []
        lines = [
            "Fila final do block:",
            f"- Total inicial: {summary.get('inicial_total', 0)}",
            f"- Total final: {summary.get('final_total', 0)}",
            f"- Bloquear: {summary.get('final_bloquear', 0)}",
            f"- Desbloquear: {summary.get('final_desbloquear', 0)}",
        ]
        if items:
            lines.append("")
            lines.append("Primeiros itens:")
            for item in items[:20]:
                lines.append(f"- {item.colaborador_nome} | {item.acao_final}")
        return "\n".join(lines)

    def _format_agenda_tasks_answer(self, tool_result: dict[str, Any]) -> str:
        items = tool_result.get("items") or []
        if not items:
            return "Nenhuma task agendada encontrada."
        lines = ["Agenda de tasks:"]
        for item in items[:15]:
            next_run = item.get("next_run")
            label = next_run.strftime("%d/%m/%Y %H:%M") if hasattr(next_run, "strftime") else "-"
            repeats = item.get("repeats")
            lines.append(
                f"- {item.get('name')} | proxima: {label} | tipo: {item.get('schedule_type')} | repeats: {repeats}"
            )
        return "\n".join(lines)

    def _format_logs_block_answer(self, tool_result: dict[str, Any]) -> str:
        latest_run = tool_result.get("latest_run")
        items = tool_result.get("items") or []
        lines = ["Logs recentes do block:"]
        if latest_run:
            lines.append(
                f"- Ultima verificacao: {latest_run.started_at.strftime('%d/%m/%Y %H:%M')} | status: {latest_run.status}"
            )
        for item in items[:10]:
            when = item.get("executado_em")
            label = when.strftime("%d/%m/%Y %H:%M") if hasattr(when, "strftime") else "-"
            lines.append(
                f"- {label} | {item.get('usuario_ad') or '-'} | {item.get('acao')} | {item.get('resultado')} | {item.get('mensagem') or '-'}"
            )
        return "\n".join(lines)

    def _format_dashboard_answer(self, tool_result: dict[str, Any]) -> str:
        if not tool_result.get("success"):
            return tool_result.get("message") or "Nao consegui gerar o dashboard."
        return (
            f"Dashboard gerado para {tool_result.get('month'):02d}/{tool_result.get('year')}.\n"
            f"Arquivo: {tool_result.get('file_name')}\n"
            f"Caminho: {tool_result.get('output_path')}"
        )

    def _format_docusign_answer(self, tool_result: dict[str, Any]) -> str:
        status = tool_result.get("status") or "-"
        message = tool_result.get("message") or "-"
        downloaded_path = tool_result.get("downloaded_path") or ""
        lines = [f"DocuSign {tool_result.get('term')}: {status}", message]
        if downloaded_path:
            lines.append(f"Arquivo: {downloaded_path}")
        pending = tool_result.get("pending_signers") or []
        if pending:
            lines.append("Pendencias:")
            for item in pending:
                lines.append(f"- {item}")
        return "\n".join(lines)

    def _format_alertas_kanbanize_answer(self, tool_result: dict[str, Any]) -> str:
        items = tool_result.get("items") or []
        if not items:
            return "Nao encontrei alertas ativos no Kanbanize."
        lines = [f"Alertas ativos do Kanbanize: {len(items)}"]
        for item in items[:15]:
            lines.append(
                f"- Card {item.get('card_id')} | {item.get('card_title')} | {item.get('days_in_column')} dia(s)"
            )
        return "\n".join(lines)

    def _format_action_result_answer(self, tool_result: dict[str, Any]) -> str:
        if not tool_result.get("success"):
            return tool_result.get("message") or "Acao nao executada."
        result = tool_result.get("result") or {}
        lines = ["Acao executada com sucesso."]
        for key, value in result.items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                lines.append(f"- {key}: {value}")
        return "\n".join(lines)

    def _format_alterar_totvs_answer(self, tool_result: dict[str, Any]) -> str:
        if not tool_result.get("success"):
            return tool_result.get("message") or "Nao consegui alterar o TOTVS."
        colaborador = tool_result.get("colaborador") or {}
        totvs = tool_result.get("totvs") or {}
        return (
            f"Totvs - {colaborador.get('nome')}\n"
            f"STATUS: {totvs.get('status') or '-'}\n"
            f"USUARIO: {totvs.get('username') or '-'}"
        )

    def _format_message_only_answer(self, tool_result: dict[str, Any]) -> str:
        return tool_result.get("message") or ("Acao executada." if tool_result.get("success") else "Acao nao executada.")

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
        docs = rag_context.docs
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
                        "Responda apenas com base nos trechos fornecidos. "
                        "Se a resposta nao estiver clara nos trechos, diga isso. "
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
            messages.append(
                {
                    "role": "system",
                    "content": "Trechos encontrados:\n" + "\n".join(
                        f"- Fonte: {item['source']}\nTrecho: {item['text'][:500]}"
                        for item in docs
                    ),
                }
            )
            messages.append({"role": "user", "content": text})

            try:
                payload = self.client.chat_with_options(
                    messages,
                    model=model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                text_response = payload["choices"][0]["message"]["content"].strip()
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
                max_tokens=max_tokens,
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
            text_response = payload["choices"][0]["message"]["content"].strip()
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
        LangSessionState.objects.update_or_create(
            user_key=user_key,
            session_key=session_key,
            is_active=True,
            defaults={
                "pending_tool": tool_name,
                "pending_arguments_json": {"original_text": original_text},
                "pending_candidates_json": self._json_safe(candidates),
                "prompt_text": original_text,
            },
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
        LangSessionState.objects.update_or_create(
            user_key=user_key,
            session_key=session_key,
            is_active=True,
            defaults={
                "pending_tool": tool_name,
                "pending_arguments_json": self._json_safe(arguments),
                "pending_candidates_json": [],
                "prompt_text": original_text,
            },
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
        normalized = " ".join((text or "").strip().lower().split())
        if not normalized:
            return None
        for item in candidates:
            values = [
                str(item.get("nome") or "").lower(),
                str(item.get("email") or "").lower(),
                str(item.get("login_ad") or "").lower(),
            ]
            if any(normalized == value for value in values if value):
                return item
        for item in candidates:
            values = [
                str(item.get("nome") or "").lower(),
                str(item.get("email") or "").lower(),
                str(item.get("login_ad") or "").lower(),
            ]
            if any(normalized in value for value in values if value):
                return item
        return None
