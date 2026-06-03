from __future__ import annotations

from collections import Counter
from typing import Iterable

from django.db.models import Q
from django.db.utils import OperationalError, ProgrammingError
from django.utils import timezone

from apps.lang.models import LangMemory


def normalize_text(value: str) -> str:
    return " ".join((value or "").strip().lower().split())


class MemoryService:
    DEFAULT_CATEGORIES = (
        "user_preference",
        "project_context",
        "technical_constraint",
        "decision",
        "integration_context",
        "operational_rule",
        "business_fact",
    )
    MEMORY_TYPES = ("semantic", "episodic", "procedural", "preference")

    def retrieve(
        self,
        *,
        user_key: str,
        query: str,
        session_key: str = "",
        categories: Iterable[str] | None = None,
        memory_types: Iterable[str] | None = None,
        top_k: int = 5,
    ) -> list[dict]:
        normalized_query = normalize_text(query)
        if not normalized_query:
            return []

        terms = [term for term in normalized_query.split() if len(term) >= 3]
        queryset = LangMemory.objects.filter(user_key=user_key, is_active=True)
        if session_key:
            queryset = queryset.filter(Q(session_key="") | Q(session_key=session_key))
        if categories:
            queryset = queryset.filter(category__in=list(categories))
        if memory_types:
            queryset = queryset.filter(memory_type__in=list(memory_types))

        if terms:
            query_filter = Q()
            for term in terms:
                query_filter |= Q(normalized_content__icontains=term)
            queryset = queryset.filter(query_filter)

        try:
            items = list(queryset[:50])
        except (OperationalError, ProgrammingError):
            return []
        scored = []
        for item in items:
            score = self._score(normalized_query, item.normalized_content, item.importance)
            if score <= 0:
                continue
            scored.append((score, item))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        selected = [item for _, item in scored[:top_k]]
        now = timezone.now()
        for item in selected:
            item.access_count += 1
            item.last_accessed_at = now
            item.save(update_fields=["access_count", "last_accessed_at"])

        return [
            {
                "id": item.id,
                "memory_type": item.memory_type,
                "category": item.category,
                "content": item.content,
                "importance": item.importance,
                "confidence": item.confidence,
                "source_message": item.source_message,
                "metadata": item.metadata_json,
            }
            for item in selected
        ]

    def register(
        self,
        *,
        user_key: str,
        content: str,
        category: str,
        memory_type: str = "semantic",
        importance: int = 3,
        confidence: float = 1.0,
        session_key: str = "",
        source_message: str = "",
        metadata: dict | None = None,
    ) -> tuple[bool, LangMemory | None, str]:
        normalized_content = normalize_text(content)
        if not normalized_content:
            return False, None, "Conteudo vazio."
        if not self._is_relevant(normalized_content, importance):
            return False, None, "Memoria sem relevancia suficiente."
        memory_type = memory_type if memory_type in self.MEMORY_TYPES else "semantic"
        confidence = max(0.0, min(float(confidence or 1.0), 1.0))

        try:
            existing = LangMemory.objects.filter(
                user_key=user_key,
                session_key=session_key,
                normalized_content=normalized_content,
                category=category,
                memory_type=memory_type,
            ).first()
        except (OperationalError, ProgrammingError):
            return False, None, "Tabela de memorias indisponivel. Rode as migrations."
        if existing:
            existing.importance = max(existing.importance, importance)
            existing.confidence = max(existing.confidence, confidence)
            existing.updated_at = timezone.now()
            existing.metadata_json = metadata or existing.metadata_json
            existing.save(update_fields=["importance", "confidence", "updated_at", "metadata_json"])
            return False, existing, "Memoria ja existente."

        try:
            memory = LangMemory.objects.create(
                user_key=user_key,
                session_key=session_key,
                memory_type=memory_type,
                category=category,
                content=content.strip(),
                normalized_content=normalized_content,
                importance=max(0, min(int(importance or 3), 9)),
                confidence=confidence,
                source_message=source_message.strip(),
                metadata_json=metadata or {},
            )
        except (OperationalError, ProgrammingError):
            return False, None, "Tabela de memorias indisponivel. Rode as migrations."
        return True, memory, "Memoria registrada."

    def _is_relevant(self, normalized_content: str, importance: int) -> bool:
        if importance <= 2:
            return False
        ignored = {
            "oi",
            "ola",
            "olá",
            "bom dia",
            "boa tarde",
            "boa noite",
            "ok",
            "valeu",
            "obrigado",
        }
        return normalized_content not in ignored

    def _score(self, normalized_query: str, normalized_content: str, importance: int) -> float:
        query_terms = normalized_query.split()
        content_terms = normalized_content.split()
        if not query_terms or not content_terms:
            return 0
        query_counts = Counter(query_terms)
        content_counts = Counter(content_terms)
        overlap = sum(min(content_counts[term], count) for term, count in query_counts.items())
        recency_bonus = 0.2
        return float(overlap) + (importance * 0.5) + recency_bonus


__all__ = ["MemoryService", "normalize_text"]
