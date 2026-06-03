from __future__ import annotations

from collections import Counter

from django.db import OperationalError, ProgrammingError
from django.db.models import Count, Q
from django.utils import timezone

from apps.lang.models import (
    LangConversationLog,
    LangExecutionRun,
    LangKnowledgeDocument,
    LangInboundMessage,
    LangMemory,
    LangSessionState,
)
from apps.lang.retry_policy import LangRetryPolicy
from apps.lang.tool_health_service import ToolHealthService


class LangStudioService:
    """Monta a visão operacional inicial do Agent Control Studio."""

    STATUS_FILTERS = (
        ("", "Todos"),
        (LangInboundMessage.STATUS_PENDING, "Pendentes"),
        (LangInboundMessage.STATUS_PROCESSING, "Processando"),
        (LangInboundMessage.STATUS_WAITING_CONFIRMATION, "Aguardando confirmação"),
        (LangInboundMessage.STATUS_DONE, "Concluídas"),
        (LangInboundMessage.STATUS_FAILED, "Falhas"),
        (LangInboundMessage.STATUS_IGNORED, "Ignoradas"),
    )
    PHASE_ORDER = ("entrada", "roteamento", "contexto", "tool", "resposta", "memoria", "background")
    PHASE_LABELS = {
        "entrada": "Entrada",
        "roteamento": "Roteamento",
        "contexto": "Contexto",
        "tool": "Tool",
        "resposta": "Resposta",
        "memoria": "Memória",
        "background": "Background",
    }

    def dashboard_context(self, filters: dict[str, str] | None = None) -> dict:
        now = timezone.localtime()
        today = now.date()
        filters = self._clean_filters(filters or {})

        recent_messages_qs = self._filtered_messages(filters).order_by("-created_at", "-id")[:24]
        recent_inbound = list(recent_messages_qs)
        pending_states_qs = (
            LangSessionState.objects.filter(is_active=True)
            .exclude(pending_tool="")
            .order_by("-updated_at")[:8]
        )
        pending_states = list(pending_states_qs)
        waiting_messages_count = LangInboundMessage.objects.filter(
            status=LangInboundMessage.STATUS_WAITING_CONFIRMATION
        ).count()
        pending_session_count = len(pending_states)

        tool_counter: Counter[str] = Counter()
        route_counter: Counter[str] = Counter()
        recent_messages: list[dict] = []

        for message in recent_inbound:
            # Pegamos o run mais recente (se existir) para pegar a rota e tools
            last_run = message.execution_runs.order_by("-started_at").first()
            tool_names = []
            route_name = "chat"
            duration_ms = 0
            if last_run:
                if last_run.tool_name:
                    tool_names.append(last_run.tool_name)
                route_name = last_run.route_name or "chat"
                duration_ms = last_run.duration_ms or 0

            # Label legível de tempo
            if duration_ms == 0:
                duration_label = "-"
                duration_tone = "slate"
            elif duration_ms < 1000:
                duration_label = f"{duration_ms}ms"
                duration_tone = "emerald"
            elif duration_ms < 5000:
                duration_label = f"{duration_ms / 1000:.1f}s"
                duration_tone = "amber"
            else:
                duration_label = f"{duration_ms / 1000:.1f}s"
                duration_tone = "rose"

            # Token usage
            tokens_used = 0
            tokens_per_sec_str = ""
            if last_run and last_run.metrics_json:
                usage = last_run.metrics_json.get("usage") or {}
                tokens_used = usage.get("total_tokens") or 0
                elapsed = last_run.metrics_json.get("elapsed_seconds") or 0.0
                if tokens_used and elapsed > 0:
                    tokens_per_sec_str = f"{tokens_used / elapsed:.1f} t/s"

            recent_messages.append(
                {
                    "id": message.id,
                    "created_at": timezone.localtime(message.created_at),
                    "user_key": message.user_key,
                    "session_key": message.session_key or "-",
                    "input_text": message.input_text,
                    "final_answer": message.response_text or message.error_message or "-",
                    "tool_names": tool_names,
                    "route_name": route_name,
                    "status": message.status,
                    "duration_ms": duration_ms,
                    "duration_label": duration_label,
                    "duration_tone": duration_tone,
                    "tokens_used": tokens_used,
                    "tokens_per_sec": tokens_per_sec_str,
                    "error_kind": LangRetryPolicy.classify_error(message.error_message),
                    "can_retry": LangRetryPolicy.can_retry(message),
                    "can_cancel": LangRetryPolicy.can_cancel(message),
                }
            )
            
        # Manter estatísticas globais via ConversationLogs para o gráfico (ou Runs)
        for run in LangExecutionRun.objects.all()[:100]:
            if run.route_name:
                route_counter[run.route_name] += 1
            if run.tool_name:
                tool_counter[run.tool_name] += 1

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
        
        max_route_count = route_usage[0]["count"] if route_usage else 1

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
                    "label": "Pendências de sessão",
                    "value": pending_session_count,
                    "tone": "amber",
                    "hint": "estado conversacional aguardando resposta do usuário",
                },
                {
                    "label": "Memórias ativas",
                    "value": LangMemory.objects.filter(is_active=True).count(),
                    "tone": "mint",
                    "hint": "contextos duráveis salvos para reutilização futura",
                },
                {
                    "label": "Chunks de conhecimento",
                    "value": self._get_chroma_total(),
                    "tone": "slate",
                    "hint": "documentos indexados no ChromaDB (RAG)",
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
                    "value": "Ativo",
                    "status": "healthy",
                    "description": "O canal do WhatsApp já usa o Lang como fluxo principal no ambiente homologado.",
                },
                *self._integration_health_cards(),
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
                    "count": waiting_messages_count,
                },
                {
                    "label": "Pendencias de sessao",
                    "count": len(pending_states),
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
            "active_filters": filters,
            "status_filters": self.STATUS_FILTERS,
            "route_filters": self._route_filter_options(),
            "tool_filters": self._tool_filter_options(),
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
            "max_route_count": max_route_count,
            "memory_breakdown": memory_breakdown,
            "rag_documents": self._get_rag_documents(),
            "rag_total_chunks": self._get_chroma_total(),
            "knowledge_documents": self._get_knowledge_documents(),
        }

    def _clean_filters(self, filters: dict[str, str]) -> dict[str, str]:
        return {
            "status": (filters.get("status") or "").strip(),
            "route": (filters.get("route") or "").strip(),
            "tool": (filters.get("tool") or "").strip(),
            "q": (filters.get("q") or "").strip(),
        }

    def _filtered_messages(self, filters: dict[str, str]):
        queryset = LangInboundMessage.objects.all()
        if filters["status"]:
            queryset = queryset.filter(status=filters["status"])
        if filters["route"]:
            queryset = queryset.filter(execution_runs__route_name=filters["route"])
        if filters["tool"]:
            queryset = queryset.filter(execution_runs__tool_name=filters["tool"])
        if filters["q"]:
            term = filters["q"]
            queryset = queryset.filter(
                Q(input_text__icontains=term)
                | Q(user_key__icontains=term)
                | Q(response_text__icontains=term)
                | Q(error_message__icontains=term)
            )
        return queryset.distinct()

    def _route_filter_options(self) -> list[str]:
        return list(
            LangExecutionRun.objects.exclude(route_name="")
            .values_list("route_name", flat=True)
            .distinct()
            .order_by("route_name")
        )

    def _tool_filter_options(self) -> list[str]:
        return list(
            LangExecutionRun.objects.exclude(tool_name="")
            .values_list("tool_name", flat=True)
            .distinct()
            .order_by("tool_name")
        )

    def _get_chroma_total(self) -> int:
        """Retorna o total de chunks indexados no ChromaDB."""
        try:
            from apps.lang.rag_service import RAGService
            return RAGService().collection.count()
        except Exception:
            return 0

    def _get_rag_documents(self) -> list[dict]:
        """Retorna a lista de documentos e quantidade de chunks no ChromaDB."""
        try:
            from apps.lang.rag_service import RAGService
            rag = RAGService()
            total = rag.collection.count()
            if total == 0:
                return []

            # Pega todos os metadados para listar fontes únicas
            result = rag.collection.get(include=["metadatas"])
            sources: dict[str, int] = {}
            for meta in (result.get("metadatas") or []):
                src = meta.get("source", "desconhecido") if meta else "desconhecido"
                sources[src] = sources.get(src, 0) + 1

            return [
                {"source": src, "chunks": count}
                for src, count in sorted(sources.items(), key=lambda x: -x[1])
            ]
        except Exception:
            return []

    def _get_knowledge_documents(self) -> list[LangKnowledgeDocument]:
        try:
            return list(
                LangKnowledgeDocument.objects.filter(is_active=True).order_by("-created_at")[:12]
            )
        except (OperationalError, ProgrammingError):
            return []

    def message_timeline(self, message: LangInboundMessage) -> list[dict]:
        timeline = []
        for index, run in enumerate(message.execution_runs.all().order_by("-started_at"), start=1):
            steps = list(run.steps.all().order_by("step_order", "id"))
            phase_map = self._build_phase_map(steps)
            slowest_step = max(steps, key=lambda step: step.duration_ms or 0, default=None)
            timeline.append(
                {
                    "run": run,
                    "index": index,
                    "title": run.tool_name or run.route_name or "chat",
                    "duration_label": self._duration_label(run.duration_ms),
                    "status_tone": self._status_tone(run.status),
                    "phase_summary": self._phase_summary(phase_map, run.duration_ms),
                    "phases": [phase_map[key] for key in self.PHASE_ORDER if phase_map[key]["steps"]],
                    "slowest_step": slowest_step,
                }
            )
        return timeline

    def _build_phase_map(self, steps: list) -> dict[str, dict]:
        phase_map = {
            key: {"key": key, "label": self.PHASE_LABELS[key], "duration_ms": 0, "steps": [], "tone": "slate"}
            for key in self.PHASE_ORDER
        }
        for step in steps:
            phase = self._step_phase(step.step_name)
            phase_map[phase]["steps"].append(
                {
                    "step": step,
                    "duration_label": self._duration_label(step.duration_ms),
                    "tone": self._duration_tone(step.duration_ms),
                    "width": min(max(int(((step.duration_ms or 0) / 10000) * 100), 3), 100),
                }
            )
            phase_map[phase]["duration_ms"] += step.duration_ms or 0
        for phase in phase_map.values():
            phase["duration_label"] = self._duration_label(phase["duration_ms"])
            phase["tone"] = self._duration_tone(phase["duration_ms"])
        return phase_map

    def _phase_summary(self, phase_map: dict[str, dict], total_duration_ms: int) -> list[dict]:
        total = max(total_duration_ms or sum(item["duration_ms"] for item in phase_map.values()), 1)
        summary = []
        for key in self.PHASE_ORDER:
            phase = phase_map[key]
            if not phase["steps"]:
                continue
            summary.append(
                {
                    "label": phase["label"],
                    "duration_label": phase["duration_label"],
                    "tone": phase["tone"],
                    "width": min(max(int((phase["duration_ms"] / total) * 100), 4), 100),
                }
            )
        return summary

    def _step_phase(self, step_name: str) -> str:
        normalized = (step_name or "").lower()
        if "route" in normalized or "router" in normalized:
            return "roteamento"
        if "search_docs" in normalized or "retrieve_memory" in normalized:
            return "contexto"
        if normalized.startswith("run_tool") or "tool:" in normalized:
            return "tool"
        if "direct_chat" in normalized or "response" in normalized or "answer" in normalized:
            return "resposta"
        if "memory_agent" in normalized or "memory" in normalized:
            return "memoria"
        if "background" in normalized or "postprocess" in normalized or "enqueued" in normalized:
            return "background"
        if "langgraph_invoke" in normalized:
            return "entrada"
        return "resposta"

    def _duration_label(self, duration_ms: int | None) -> str:
        duration_ms = duration_ms or 0
        if duration_ms < 1000:
            return f"{duration_ms}ms"
        return f"{duration_ms / 1000:.1f}s"

    def _duration_tone(self, duration_ms: int | None) -> str:
        duration_ms = duration_ms or 0
        if duration_ms >= 5000:
            return "rose"
        if duration_ms >= 1500:
            return "amber"
        if duration_ms > 0:
            return "emerald"
        return "slate"

    def _status_tone(self, status: str) -> str:
        if status == LangExecutionRun.STATUS_COMPLETED:
            return "emerald"
        if status == LangExecutionRun.STATUS_WAITING_CONFIRMATION:
            return "amber"
        if status == LangExecutionRun.STATUS_FAILED:
            return "rose"
        return "slate"

    def _integration_health_cards(self) -> list[dict]:
        checks = [
            ("TOTVS / Sync", ToolHealthService.check_totvs),
            ("Kanbanize", ToolHealthService.check_kanbanize),
        ]
        cards = []
        for label, checker in checks:
            healthy = checker()
            cards.append(
                {
                    "label": label,
                    "value": "OK" if healthy else "Indisponível",
                    "status": "healthy" if healthy else "planned",
                    "description": "Integração respondendo normalmente." if healthy else "A integração falhou no health check mais recente.",
                }
            )
        return cards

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
