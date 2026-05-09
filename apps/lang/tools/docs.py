from __future__ import annotations

from typing import Any

from apps.lang.knowledge_base import KnowledgeBase
from apps.lang.memory_service import MemoryService
from apps.lang.tools.base import BaseTool, ToolContext


class SearchDocsTool(BaseTool):
    name = "search_docs"
    description = "Busca trechos relevantes na base local de documentacao e integracoes."
    capability_group = "Conhecimento"
    capability_examples = [
        "como funciona a integracao com Ninja?",
        "qual endpoint o TOTVS usa?",
    ]

    def __init__(self, knowledge_base: KnowledgeBase | None = None) -> None:
        self.knowledge_base = knowledge_base or KnowledgeBase()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        query = str(arguments.get("query") or "").strip()
        top_k = int(arguments.get("top_k") or 3)
        items = self.knowledge_base.search(query, top_k=top_k)
        return {"tool": self.name, "query": query, "items": items, "count": len(items)}


class RetrieveMemoryTool(BaseTool):
    name = "retrieve_memory"
    description = "Busca memorias relevantes persistidas no banco."
    capability_group = "Conhecimento"
    capability_examples = [
        "o que decidimos sobre memoria do agente?",
        "qual contexto do projeto foi salvo?",
    ]

    def __init__(self, memory_service: MemoryService | None = None) -> None:
        self.memory_service = memory_service or MemoryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        query = str(arguments.get("query") or "").strip()
        top_k = int(arguments.get("top_k") or 3)
        items = self.memory_service.retrieve(
            user_key=context.user_key,
            session_key=context.session_key,
            query=query,
            top_k=top_k,
        )
        return {"tool": self.name, "query": query, "items": items, "count": len(items)}
