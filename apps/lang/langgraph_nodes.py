from __future__ import annotations

from typing import Any

from apps.lang.memory_agent import MemoryAgent
from apps.lang.services import LangService
from apps.lang.tools import ToolContext

from apps.lang.langgraph_state import LangGraphState


def _service() -> LangService:
    return LangService()


def resume_session_node(state: LangGraphState) -> LangGraphState:
    service = _service()
    text = state["user_input"]
    user_key = state.get("user_key", "terminal")
    session_key = state.get("session_key", "")

    resumed = service._resume_pending_confirmation(
        text=text,
        user_key=user_key,
        session_key=session_key,
    )
    if resumed is not None:
        return {
            "route": "completed",
            "route_reason": "Confirmacao de desambiguacao da sessao.",
            "router_raw_response": "",
            "final_answer": resumed["text"],
            "result_payload": resumed,
        }

    resumed = service._resume_pending_clarification(
        text=text,
        user_key=user_key,
        session_key=session_key,
    )
    if resumed is not None:
        return {
            "route": "completed",
            "route_reason": "Continuacao de esclarecimento da sessao.",
            "router_raw_response": "",
            "final_answer": resumed["text"],
            "result_payload": resumed,
        }

    return {}


def route_with_model_node(state: LangGraphState) -> LangGraphState:
    service = _service()
    text = state["user_input"]
    decision = service.intent_router.decide(text)
    router_raw_response = ""
    model_direct_answer = ""

    if state.get("use_model_router", True):
        try:
            model_route = service.model_router.decide(
                text=text,
                available_tools=service.tool_registry.list_tools(),
                model=state.get("model"),
            )
            router_raw_response = model_route.raw_response
            if model_route.should_use_tool and service.tool_registry.has_tool(model_route.tool_name):
                decision.route = model_route.route or decision.route
                decision.should_use_tool = True
                decision.tool_name = model_route.tool_name
                decision.tool_arguments = model_route.tool_arguments or {}
                decision.tool_arguments.setdefault("original_text", text)
                decision.reason = model_route.reason or decision.reason
            elif not model_route.should_use_tool and model_route.final_answer:
                model_direct_answer = model_route.final_answer
                decision.reason = model_route.reason or decision.reason
        except Exception as exc:
            return {
                "route": "completed",
                "route_reason": "Falha no roteamento do modelo.",
                "router_raw_response": "",
                "final_answer": f"Falha ao interpretar a intencao no LangGraph: {exc}",
                "error_message": str(exc),
            }

    decision = service._validate_and_adjust_decision(text, decision)
    if model_direct_answer and decision.route == "chat" and not decision.should_use_tool:
        decision.final_answer = model_direct_answer
    return {
        "route": decision.route,
        "route_reason": decision.reason,
        "router_raw_response": router_raw_response,
        "tool_name": getattr(decision, "tool_name", "") or "",
        "tool_arguments": getattr(decision, "tool_arguments", {}) or {},
        "final_answer": getattr(decision, "final_answer", "") or "",
    }


def clarify_node(state: LangGraphState) -> LangGraphState:
    service = _service()
    text = state["user_input"]
    user_key = state.get("user_key", "terminal")
    session_key = state.get("session_key", "")
    final_answer = state.get("final_answer") or "Pode esclarecer melhor o que voce quer consultar?"
    service._store_pending_clarification(
        user_key=user_key,
        session_key=session_key,
        subject_text=text,
    )
    result = service._build_direct_answer_result(
        text=text,
        final_answer=final_answer,
        user_key=user_key,
        session_key=session_key,
        model=state.get("model"),
        route_reason=state.get("route_reason", ""),
        raw_router_response=state.get("router_raw_response", ""),
    )
    return {
        "route": "completed",
        "final_answer": result["text"],
        "result_payload": result,
    }


def search_docs_node(state: LangGraphState) -> LangGraphState:
    service = _service()
    result = service.answer_docs_question(
        text=state["user_input"],
        user_key=state.get("user_key", "terminal"),
        session_key=state.get("session_key", ""),
        model=state.get("model"),
        temperature=state.get("temperature", 0.0),
        max_tokens=state.get("max_tokens"),
    )
    result["route_reason"] = state.get("route_reason", "")
    result["router_raw_response"] = state.get("router_raw_response", "")
    return {
        "route": "completed",
        "final_answer": result["text"],
        "result_payload": result,
    }


def retrieve_memory_node(state: LangGraphState) -> LangGraphState:
    service = _service()
    tool_result = service.tool_registry.run(
        state.get("tool_name") or "retrieve_memory",
        _ensure_tool_arguments(state, default_query=state["user_input"]),
        context=ToolContext(
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
        ),
    )
    result = service.answer_memory_question(
        text=state["user_input"],
        tool_result=tool_result,
        user_key=state.get("user_key", "terminal"),
        session_key=state.get("session_key", ""),
        model=state.get("model"),
        temperature=state.get("temperature", 0.0),
        max_tokens=state.get("max_tokens"),
    )
    result["route_reason"] = state.get("route_reason", "")
    result["router_raw_response"] = state.get("router_raw_response", "")
    return {
        "route": "completed",
        "tool_result": tool_result,
        "final_answer": result["text"],
        "result_payload": result,
    }


def run_domain_tool_node(state: LangGraphState) -> LangGraphState:
    service = _service()
    tool_name = state.get("tool_name", "")
    tool_result = service.tool_registry.run(
        tool_name,
        _ensure_tool_arguments(state, default_query=state["user_input"]),
        context=ToolContext(
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
        ),
    )

    route = state.get("route")
    if route == "tool":
        result = service.answer_tool_result(
            text=state["user_input"],
            tool_name=tool_name,
            tool_result=tool_result,
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
            model=state.get("model"),
        )
    elif route == "colaborador":
        result = service.answer_colaborador_question(
            text=state["user_input"],
            tool_result=tool_result,
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
            model=state.get("model"),
        )
    elif route == "gestor":
        result = service.answer_gestor_question(
            text=state["user_input"],
            tool_result=tool_result,
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
            model=state.get("model"),
        )
    elif route == "totvs":
        result = service.answer_totvs_question(
            text=state["user_input"],
            tool_result=tool_result,
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
            model=state.get("model"),
        )
    elif route == "ativos_ninja":
        result = service.answer_ativos_ninja_question(
            text=state["user_input"],
            tool_result=tool_result,
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
            model=state.get("model"),
        )
    elif route == "capabilities":
        result = service.answer_capabilities_question(
            text=state["user_input"],
            tool_result=tool_result,
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
            model=state.get("model"),
        )
    elif route == "ferias":
        result = service.answer_ferias_question(
            text=state["user_input"],
            tool_result=tool_result,
            user_key=state.get("user_key", "terminal"),
            session_key=state.get("session_key", ""),
            model=state.get("model"),
        )
    else:
        raise ValueError(f"Rota de tool nao suportada no LangGraph: {route}")

    result["route_reason"] = state.get("route_reason", "")
    result["router_raw_response"] = state.get("router_raw_response", "")
    safe_tool_result = service._json_safe(tool_result)
    return {
        "route": "completed",
        "tool_result": safe_tool_result,
        "final_answer": result["text"],
        "result_payload": result,
    }


def chat_node(state: LangGraphState) -> LangGraphState:
    service = _service()
    result = service._ask_with_optional_context(
        text=state["user_input"],
        user_key=state.get("user_key", "terminal"),
        session_key=state.get("session_key", ""),
        system_prompt=state.get("system_prompt"),
        profile=state.get("profile", "normal"),
        direct=state.get("direct", False),
        model=state.get("model"),
        temperature=state.get("temperature", 0.2),
        max_tokens=state.get("max_tokens"),
        include_docs=True,
    )
    result["route_reason"] = state.get("route_reason", "")
    result["router_raw_response"] = state.get("router_raw_response", "")
    return {
        "route": "completed",
        "final_answer": result["text"],
        "result_payload": result,
    }


def memory_agent_node(state: LangGraphState) -> LangGraphState:
    if not state.get("use_memory_agent", True):
        return {}
    payload = state.get("result_payload") or {}
    final_answer = payload.get("text") or state.get("final_answer") or ""
    if not final_answer:
        return {}
    result = MemoryAgent().process_interaction(
        user_key=state.get("user_key", "terminal"),
        session_key=state.get("session_key", ""),
        user_input=state["user_input"],
        final_answer=final_answer,
        route=payload.get("profile") or state.get("route", "chat"),
        tool_calls=payload.get("tool_calls") or [],
        model=state.get("model"),
    )
    payload.setdefault("memory_agent", result)
    return {
        "result_payload": payload,
        "memory_agent_result": result,
    }


def passthrough_node(state: LangGraphState) -> LangGraphState:
    return state


def decide_after_resume(state: LangGraphState) -> str:
    if state.get("route") == "completed":
        return "done"
    return "route"


def decide_after_routing(state: LangGraphState) -> str:
    route = state.get("route", "chat")
    if route == "clarify":
        return "clarify"
    if route == "docs":
        return "docs"
    if route == "memory":
        return "memory"
    if route in {"tool", "colaborador", "gestor", "totvs", "ativos_ninja", "capabilities", "ferias"}:
        return "tool"
    return "chat"


def _ensure_tool_arguments(state: LangGraphState, *, default_query: str) -> dict[str, Any]:
    arguments = dict(state.get("tool_arguments") or {})
    if "query" not in arguments and "term" not in arguments:
        arguments["query"] = default_query
    arguments.setdefault("original_text", default_query)
    return arguments
