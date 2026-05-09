from __future__ import annotations

from typing import Any

from apps.lang.memory_extractor import MemoryExtractor
from apps.lang.memory_policy import MemoryPolicy
from apps.lang.memory_service import MemoryService
from integrations.lmstudio.client import LMStudioClient


class MemoryAgent:
    """Subagente que extrai, valida e persiste memoria duravel."""

    def __init__(
        self,
        *,
        client: LMStudioClient | None = None,
        memory_service: MemoryService | None = None,
        extractor: MemoryExtractor | None = None,
        policy: MemoryPolicy | None = None,
    ) -> None:
        self.client = client or LMStudioClient()
        self.memory_service = memory_service or MemoryService()
        self.extractor = extractor or MemoryExtractor(client=self.client)
        self.policy = policy or MemoryPolicy()

    def process_interaction(
        self,
        *,
        user_key: str,
        session_key: str,
        user_input: str,
        final_answer: str,
        route: str,
        tool_calls: list[dict] | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        candidate = self.extractor.extract(
            user_input=user_input,
            final_answer=final_answer,
            route=route,
            tool_calls=tool_calls or [],
            model=model,
        )
        decision = self.policy.decide(candidate)
        if not decision.should_store:
            return {"stored": False, "reason": decision.reason}

        candidate = decision.candidate
        stored, memory, reason = self.memory_service.register(
            user_key=user_key,
            session_key=session_key,
            content=candidate.content,
            memory_type=candidate.memory_type,
            category=candidate.category,
            importance=candidate.importance,
            confidence=candidate.confidence,
            source_message=user_input,
            metadata={
                "route": route,
                "memory_agent_reason": candidate.reason,
                "policy_reason": decision.reason,
                "source": "memory_agent",
            },
        )
        return {
            "stored": stored,
            "memory_id": getattr(memory, "id", None),
            "memory_type": candidate.memory_type,
            "category": candidate.category,
            "importance": candidate.importance,
            "confidence": candidate.confidence,
            "reason": reason,
        }
