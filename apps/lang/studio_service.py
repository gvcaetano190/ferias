from __future__ import annotations

from collections import Counter

from django.db.models import Count
from django.utils import timezone

from apps.lang.models import (
    LangConversationLog,
    LangExecutionRun,
    LangKnowledgeChunk,
    LangInboundMessage,
    LangMemory,
    LangSessionState,
)


class LangStudioService:
    """Monta a visão operacional inicial do Agent Control Studio."""

    def dashboard_context(self) -> dict:
        now = timezone.localtime()
        today = now.date()

        recent_logs_qs = LangConversationLog.objects.order_by("-created_at")[:12]
        recent_logs = list(recent_logs_qs)
        pending_states_qs = (
            LangSessionState.objects.filter(is_active=True)
            .exclude(pending_tool="")
            .order_by("-updated_at")[:8]
        )
        pending_states = list(pending_states_qs)

        tool_counter: Counter[str] = Counter()
        route_counter: Counter[str] = Counter()
        recent_messages: list[dict] = []

        for log in recent_logs:
            tool_calls = log.tool_calls_json or []
            tool_names = [item.get("tool") or item.get("name") for item in tool_calls if isinstance(item, dict)]
            tool_names = [name for name in tool_names if name]
            route_name = self._infer_route(log=log, tool_names=tool_names)
            route_counter[route_name] += 1
            for tool_name in tool_names:
                tool_counter[tool_name] += 1
            recent_messages.append(
                {
                    "created_at": timezone.localtime(log.created_at),
                    "user_key": log.user_key,
                    "session_key": log.session_key or "-",
                    "input_text": log.input_text,
                    "final_answer": log.final_answer,
                    "tool_names": tool_names,
                    "route_name": route_name,
                    "memory_hits": len(log.retrieved_memories_json or []),
                    "doc_hits": len(log.retrieved_docs_json or []),
                    "status": "WAITING_CONFIRMATION" if self._has_pending_state(log, pending_states) else "DONE",
                }
            )

        tool_usage = [
            {"name": name, "count": count}
            for name, count in tool_counter.most_common(6)
        ]
        route_usage = [
            {"name": name, "count": count}
            for name, count in route_counter.most_common()
        ]

        memory_breakdown = list(
            LangMemory.objects.filter(is_active=True)
            .values("memory_type")
            .annotate(total=Count("id"))
            .order_by("-total")
        )

        return {
            "generated_at": now,
            "summary_cards": [
                {
                    "label": "Mensagens na fila hoje",
                    "value": LangInboundMessage.objects.filter(created_at__date=today).count(),
                    "tone": "brand",
                    "hint": "entradas registradas pela camada operacional do Studio",
                },
                {
                    "label": "Confirmações pendentes",
                    "value": LangInboundMessage.objects.filter(
                        status=LangInboundMessage.STATUS_WAITING_CONFIRMATION
                    ).count() or len(pending_states),
                    "tone": "amber",
                    "hint": "ações críticas aguardando resposta na sessão",
                },
                {
                    "label": "Memórias ativas",
                    "value": LangMemory.objects.filter(is_active=True).count(),
                    "tone": "mint",
                    "hint": "contextos duráveis salvos para reutilização futura",
                },
                {
                    "label": "Chunks de conhecimento",
                    "value": LangKnowledgeChunk.objects.filter(is_active=True).count(),
                    "tone": "slate",
                    "hint": "base atual usada pelo RAG híbrido",
                },
            ],
            "operations_health": [
                {
                    "label": "Fila operacional",
                    "value": "Estrutura criada",
                    "status": "healthy",
                    "description": "Modelos de inbox, execução, steps e auditoria já existem para crescer sem refactor.",
                },
                {
                    "label": "Confirmação por sessão",
                    "value": "Ativa",
                    "status": "healthy",
                    "description": "Tools críticas já exigem confirmação vinculada à sessão.",
                },
                {
                    "label": "RAG híbrido",
                    "value": "Denso + esparso + RRF",
                    "status": "healthy",
                    "description": "Busca local já combina embeddings, termos e fusão de ranking.",
                },
                {
                    "label": "WhatsApp no Lang",
                    "value": "Pendente",
                    "status": "planned",
                    "description": "O canal ainda não foi plugado no `LangGraphService`.",
                },
            ],
            "queue_snapshot": [
                {
                    "label": "Pendentes",
                    "count": LangInboundMessage.objects.filter(
                        status=LangInboundMessage.STATUS_PENDING
                    ).count(),
                },
                {
                    "label": "Processando",
                    "count": LangInboundMessage.objects.filter(
                        status=LangInboundMessage.STATUS_PROCESSING
                    ).count(),
                },
                {
                    "label": "Aguardando confirmacao",
                    "count": LangInboundMessage.objects.filter(
                        status=LangInboundMessage.STATUS_WAITING_CONFIRMATION
                    ).count(),
                },
                {
                    "label": "Concluidas",
                    "count": LangInboundMessage.objects.filter(
                        status=LangInboundMessage.STATUS_DONE
                    ).count(),
                },
                {
                    "label": "Falhas",
                    "count": LangInboundMessage.objects.filter(
                        status=LangInboundMessage.STATUS_FAILED
                    ).count(),
                },
            ],
            "execution_overview": {
                "total_runs": LangExecutionRun.objects.count(),
                "completed_runs": LangExecutionRun.objects.filter(
                    status=LangExecutionRun.STATUS_COMPLETED
                ).count(),
                "failed_runs": LangExecutionRun.objects.filter(
                    status=LangExecutionRun.STATUS_FAILED
                ).count(),
            },
            "recent_messages": recent_messages,
            "pending_confirmations": [
                {
                    "updated_at": timezone.localtime(state.updated_at),
                    "user_key": state.user_key,
                    "session_key": state.session_key or "-",
                    "pending_tool": state.pending_tool,
                    "prompt_text": state.prompt_text,
                    "candidate_count": len(state.pending_candidates_json or []),
                }
                for state in pending_states
            ],
            "tool_usage": tool_usage,
            "route_usage": route_usage,
            "memory_breakdown": memory_breakdown,
        }

    def _has_pending_state(self, log: LangConversationLog, pending_states: list[LangSessionState]) -> bool:
        return any(
            state.user_key == log.user_key and (state.session_key or "") == (log.session_key or "")
            for state in pending_states
        )

    def _infer_route(self, *, log: LangConversationLog, tool_names: list[str]) -> str:
        if tool_names:
            tool_name = tool_names[0]
            if tool_name in {"search_docs"}:
                return "docs"
            if tool_name in {"retrieve_memory"}:
                return "memory"
            if "ferias" in tool_name or tool_name == "listar_capacidades":
                return "tool"
            return "tool"
        if log.retrieved_docs_json:
            return "docs"
        if log.retrieved_memories_json:
            return "memory"
        return "chat"
