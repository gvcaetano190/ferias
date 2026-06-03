from __future__ import annotations

from typing import Any


class LangGraphService:
    """Fachada publica do app Lang usando LangGraph como orquestrador principal."""

    def ask_with_metadata(
        self,
        text: str,
        *,
        user_key: str = "terminal",
        session_key: str = "",
        system_prompt: str | None = None,
        profile: str = "normal",
        direct: bool = False,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        use_model_router: bool = True,
        force_model_router: bool = False,
        use_memory_agent: bool = True,
        run_id: int | None = None,
    ) -> dict[str, Any]:
        from datetime import date

        from apps.lang.graph.app import lang_graph

        state = {
            "user_input": text,
            "user_key": user_key,
            "session_key": session_key,
            "run_id": run_id,
            "system_prompt": system_prompt,
            "profile": profile,
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "use_model_router": use_model_router,
            "force_model_router": force_model_router,
            "use_memory_agent": use_memory_agent,
            "direct": direct,
            "route": "",
            "route_reason": "",
            "router_raw_response": "",
            "tool_name": "",
            "tool_arguments": {},
            "tool_result": {},
            "final_answer": "",
            "result_payload": {},
            "memory_agent_result": {},
            "error_message": "",
        }
        base_id = session_key or user_key or "terminal"
        thread_id = f"{base_id}_{date.today().isoformat()}"
        result = lang_graph.invoke(
            state,
            config={"configurable": {"thread_id": thread_id}},
        )
        payload = result.get("result_payload") or {}
        if payload:
            return payload

        return {
            "text": result.get("final_answer") or "",
            "elapsed_seconds": None,
            "usage": {},
            "model": model or "",
            "profile": profile,
            "memories": [],
            "docs": [],
            "tool_calls": [],
            "route_reason": result.get("route_reason") or "",
            "router_raw_response": result.get("router_raw_response") or "",
        }


__all__ = ["LangGraphService"]
