from __future__ import annotations

from typing import Any

from apps.lang.memory.service import MemoryService
from apps.lang.rag_service import RAGService
from apps.lang.tools.base import BaseTool, ToolContext


class SearchDocsTool(BaseTool):
    name = "search_docs"
    description = "Busca trechos relevantes na base local de documentacao e integracoes."
    capability_group = "Conhecimento"
    capability_examples = [
        "como funciona a integracao com Ninja?",
        "qual endpoint o TOTVS usa?",
    ]

    def __init__(self, rag_service: RAGService | None = None) -> None:
        self.rag_service = rag_service or RAGService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        query = str(arguments.get("query") or "").strip()
        top_k = int(arguments.get("top_k") or 3)
        
        items = self.rag_service.search(query, n_results=top_k)
        formatted_items = [
            {
                "source": item["metadata"].get("source", "rag"),
                "text": item["text"],
                "metadata": item.get("metadata") or {},
                "distance": item.get("distance"),
            }
            for item in items
        ]
        return {"tool": self.name, "query": query, "items": formatted_items, "count": len(formatted_items)}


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
