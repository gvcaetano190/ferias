from __future__ import annotations

import hashlib


SAFE_CACHE_TOOL_NAMES = {
    "listar_capacidades",
}


class WhatsappCachePolicy:
    """Define quando respostas do canal WhatsApp podem ser reutilizadas com segurança."""

    def should_read_cache(self, *, text: str) -> bool:
        normalized = self._normalize(text)
        return normalized in {
            "menu",
            "ajuda",
            "help",
            "o que voce faz",
            "o que você faz",
            "o que posso fazer",
            "quais sao minhas opcoes",
            "quais são minhas opções",
            "quais sao suas opcoes",
            "quais são suas opções",
            "quais as capacidades",
            "quais suas capacidades",
        }

    def should_store_cache(
        self,
        *,
        text: str,
        tool_name: str = "",
        needs_confirmation: bool = False,
        has_media: bool = False,
        is_error: bool = False,
    ) -> bool:
        if is_error or needs_confirmation or has_media:
            return False
        if tool_name:
            return tool_name in SAFE_CACHE_TOOL_NAMES
        return self.should_read_cache(text=text)

    def build_cache_key(self, *, text: str) -> str:
        normalized = self._normalize(text)
        digest = hashlib.md5(normalized.encode("utf-8")).hexdigest()
        return f"lang:resp_cache:safe:{digest}"

    def _normalize(self, text: str) -> str:
        return " ".join((text or "").strip().lower().split())
