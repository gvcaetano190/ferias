from __future__ import annotations

import math

from django.conf import settings

from integrations.lmstudio.client import LMStudioClient, LMStudioClientError


class EmbeddingService:
    """Gera embeddings locais via endpoint OpenAI-compatible do LM Studio."""

    def __init__(self, *, client: LMStudioClient | None = None, model: str | None = None) -> None:
        self.client = client or LMStudioClient()
        self.model = model or settings.LMSTUDIO_EMBEDDING_MODEL

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        clean_texts = [text for text in texts if text]
        if not clean_texts:
            return []
        try:
            return self.client.embeddings(clean_texts, model=self.model)
        except LMStudioClientError:
            return []

    def embed_text(self, text: str) -> list[float]:
        embeddings = self.embed_texts([text])
        return embeddings[0] if embeddings else []

    @staticmethod
    def cosine_similarity(left: list[float], right: list[float]) -> float:
        if not left or not right or len(left) != len(right):
            return 0.0
        dot = sum(a * b for a, b in zip(left, right))
        left_norm = math.sqrt(sum(a * a for a in left))
        right_norm = math.sqrt(sum(b * b for b in right))
        if not left_norm or not right_norm:
            return 0.0
        return dot / (left_norm * right_norm)
