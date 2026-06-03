from __future__ import annotations

from dataclasses import dataclass

from apps.lang.memory.service import MemoryService
from apps.lang.rag_service import RAGService


@dataclass
class RagContext:
    memories: list[dict]
    docs: list[dict]

    def as_messages(self) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        if self.memories:
            memory_lines = [
                f"- [{item.get('memory_type', 'semantic')}/{item['category']}] {item['content']}"
                for item in self.memories
            ]
            messages.append(
                {
                    "role": "system",
                    "content": "Memorias relevantes do projeto/usuario:\n" + "\n".join(memory_lines),
                }
            )
        if self.docs:
            doc_lines = [
                f"- Fonte: {item['source']} | Tipo: {item.get('metadata', {}).get('source_type', '-')}"
                f" | Tags: {', '.join(item.get('metadata', {}).get('tags', [])[:5]) or '-'}"
                f" | Trecho: {item['text'][:280]}"
                for item in self.docs
            ]
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "Trechos relevantes da base local de documentacao e integracoes. "
                        "Use esses trechos como referencia prioritaria quando a pergunta for sobre APIs, "
                        "integracoes ou comportamento do sistema:\n"
                        + "\n".join(doc_lines)
                    ),
                }
            )
        return messages


class RagAgent:
    """Subagente responsavel por recuperar contexto util para a resposta."""

    def __init__(
        self,
        *,
        memory_service: MemoryService | None = None,
        rag_service: RAGService | None = None,
    ) -> None:
        self.memory_service = memory_service or MemoryService()
        self.rag_service = rag_service or RAGService()

    def retrieve_context(
        self,
        *,
        query: str,
        user_key: str,
        session_key: str = "",
        include_docs: bool = True,
        memory_top_k: int = 2,
        doc_top_k: int = 2,
        memory_types: list[str] | None = None,
    ) -> RagContext:
        memories = self.memory_service.retrieve(
            user_key=user_key,
            session_key=session_key,
            query=query,
            memory_types=memory_types,
            top_k=memory_top_k,
        )
        docs = self.rag_service.search(query, n_results=doc_top_k) if include_docs else []
        docs = [
            {
                "source": item.get("metadata", {}).get("source", "rag"),
                "title": item.get("metadata", {}).get("title", ""),
                "text": item.get("text", ""),
                "metadata": item.get("metadata") or {},
            }
            for item in docs
        ]
        return RagContext(memories=memories, docs=docs)


__all__ = ["RagAgent", "RagContext"]
