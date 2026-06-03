from __future__ import annotations

from dataclasses import dataclass

from apps.lang.memory.service import MemoryService, normalize_text
from apps.lang.memory_types import MemoryCandidate


@dataclass
class MemoryPolicyDecision:
    should_store: bool
    candidate: MemoryCandidate
    reason: str


class MemoryPolicy:
    """Aplica regras de seguranca e qualidade antes de persistir memoria."""

    ALLOWED_CATEGORIES = set(MemoryService.DEFAULT_CATEGORIES)
    ALLOWED_MEMORY_TYPES = set(MemoryService.MEMORY_TYPES)
    SENSITIVE_TERMS = (
        "email",
        "login",
        "cpf",
        "senha",
        "token",
        "api key",
        "device",
        "notebook",
    )

    def decide(self, candidate: MemoryCandidate) -> MemoryPolicyDecision:
        if not candidate.should_store:
            return MemoryPolicyDecision(False, candidate, candidate.reason or "Interacao sem memoria relevante.")

        candidate.content = " ".join(candidate.content.strip().split())
        if not candidate.content:
            return MemoryPolicyDecision(False, candidate, "Memoria sem conteudo.")
        if self._looks_sensitive(candidate.content):
            return MemoryPolicyDecision(False, candidate, "Memoria descartada por conter dado operacional/sensivel.")

        if candidate.category not in self.ALLOWED_CATEGORIES:
            candidate.category = "project_context"
        if candidate.memory_type not in self.ALLOWED_MEMORY_TYPES:
            candidate.memory_type = "semantic"
        candidate.importance = max(0, min(int(candidate.importance or 3), 9))
        candidate.confidence = max(0.0, min(float(candidate.confidence or 0.7), 1.0))
        return MemoryPolicyDecision(True, candidate, candidate.reason or "Memoria aprovada.")

    def _looks_sensitive(self, content: str) -> bool:
        normalized = normalize_text(content)
        return any(term in normalized for term in self.SENSITIVE_TERMS)


__all__ = ["MemoryPolicy", "MemoryPolicyDecision"]
