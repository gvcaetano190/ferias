from __future__ import annotations

import re
from typing import Any
from apps.lang.models import LangSessionState

class LangSessionManager:
    def store_pending_clarification(
        self,
        *,
        user_key: str,
        session_key: str,
        subject_text: str,
    ) -> None:
        LangSessionState.objects.update_or_create(
            user_key=user_key,
            session_key=session_key,
            is_active=True,
            defaults={
                "pending_tool": "clarify_intent",
                "pending_arguments_json": {"subject_text": subject_text},
                "pending_candidates_json": [],
                "prompt_text": subject_text,
            },
        )

    def store_pending_confirmation(
        self,
        *,
        user_key: str,
        session_key: str,
        tool_name: str,
        original_text: str,
        candidates: list[dict[str, Any]],
    ) -> None:
        LangSessionState.objects.update_or_create(
            user_key=user_key,
            session_key=session_key,
            is_active=True,
            defaults={
                "pending_tool": tool_name,
                "pending_arguments_json": {"query": original_text, "original_text": original_text},
                "pending_candidates_json": candidates,
                "prompt_text": original_text,
            },
        )

    def store_pending_action_confirmation(
        self,
        *,
        user_key: str,
        session_key: str,
        tool_name: str,
        original_text: str,
        arguments: dict[str, Any],
    ) -> None:
        LangSessionState.objects.update_or_create(
            user_key=user_key,
            session_key=session_key,
            is_active=True,
            defaults={
                "pending_tool": tool_name,
                "pending_arguments_json": arguments,
                "pending_candidates_json": [],
                "prompt_text": original_text,
            },
        )

    def store_pending_external_auth(
        self,
        *,
        user_key: str,
        session_key: str,
        tool_name: str,
        original_text: str,
        arguments: dict[str, Any],
    ) -> None:
        LangSessionState.objects.update_or_create(
            user_key=user_key,
            session_key=session_key,
            is_active=True,
            defaults={
                "pending_tool": "__external_auth__",
                "pending_arguments_json": {
                    "tool_name": tool_name,
                    "tool_arguments": arguments,
                },
                "pending_candidates_json": [],
                "prompt_text": original_text,
            },
        )

    def match_confirmation_candidate(self, text: str, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
        normalized = " ".join((text or "").strip().lower().split())
        match = re.search(r"\b(\d+)\b", normalized)
        if match:
            index = int(match.group(1)) - 1
            if 0 <= index < len(candidates):
                return candidates[index]
        for candidate in candidates:
            c_nome = " ".join((candidate.get("nome") or "").strip().lower().split())
            if c_nome and c_nome in normalized:
                return candidate
            c_email = " ".join((candidate.get("email") or "").strip().lower().split())
            if c_email and c_email in normalized:
                return candidate
            c_ad = " ".join((candidate.get("login_ad") or "").strip().lower().split())
            if c_ad and c_ad in normalized:
                return candidate
        return None
