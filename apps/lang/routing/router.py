from __future__ import annotations

import re

from apps.lang.rag.knowledge_base import KnowledgeBase
from apps.lang.routing.intent import RouteDecision
from apps.lang.routing.rules import RULES, check_docs


class IntentRouter:
    def __init__(self, knowledge_base: KnowledgeBase | None = None) -> None:
        self.knowledge_base = knowledge_base or KnowledgeBase()

    def decide(self, text: str) -> RouteDecision:
        normalized = " ".join((text or "").strip().lower().split())
        alnum_terms = re.findall(r"[a-zA-ZÀ-ÿ0-9_]+", normalized)
        if not normalized:
            return RouteDecision(
                route="chat",
                should_use_tool=False,
                reason="Mensagem vazia.",
            )

        for rule in RULES:
            if rule == check_docs:
                decision = rule(normalized, alnum_terms, self.knowledge_base.is_docs_query)
            else:
                decision = rule(normalized, alnum_terms)

            if decision:
                decision.tool_arguments = decision.tool_arguments or {}
                if decision.should_use_tool and not decision.tool_arguments.get("query") and not decision.tool_arguments.get("term"):
                    if decision.route in {"totvs", "gestor", "ativos_ninja", "colaborador"}:
                        decision.tool_arguments["term"] = text
                    else:
                        decision.tool_arguments["query"] = text
                return decision

        return RouteDecision(
            route="chat",
            should_use_tool=False,
            reason="Pergunta segue fluxo normal de conversa.",
            confidence=0.5,
        )


__all__ = ["IntentRouter"]
