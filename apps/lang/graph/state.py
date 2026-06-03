from __future__ import annotations

from typing import Any, Literal, TypedDict


RouteName = Literal[
    "chat",
    "clarify",
    "docs",
    "memory",
    "tool",
    "capabilities",
    "ferias",
    "colaborador",
    "gestor",
    "totvs",
    "ativos_ninja",
    "completed",
]


class LangGraphState(TypedDict, total=False):
    user_input: str
    user_key: str
    session_key: str
    run_id: int | None
    model: str | None
    profile: str
    system_prompt: str | None
    direct: bool
    temperature: float
    max_tokens: int | None
    use_model_router: bool
    force_model_router: bool
    use_memory_agent: bool
    route: RouteName
    route_reason: str
    router_raw_response: str
    tool_name: str
    tool_arguments: dict[str, Any]
    tool_result: dict[str, Any]
    final_answer: str
    result_payload: dict[str, Any]
    memory_agent_result: dict[str, Any]
    error_message: str
    usage: dict[str, int]
    elapsed_seconds: float


__all__ = ["LangGraphState", "RouteName"]
