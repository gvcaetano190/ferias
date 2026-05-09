from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MemoryCandidate:
    should_store: bool
    content: str = ""
    memory_type: str = "semantic"
    category: str = "project_context"
    importance: int = 3
    confidence: float = 0.7
    reason: str = ""
