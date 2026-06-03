from __future__ import annotations

import os

from django.conf import settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")

import django

django.setup()

try:
    from langgraph.graph import END, START, StateGraph
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "LangGraph nao esta instalado. Instale as dependencias de LangGraph para usar o Studio."
    ) from exc

from apps.lang.graph.nodes import (
    chat_node,
    clarify_node,
    decide_after_resume,
    decide_after_routing,
    memory_agent_node,
    passthrough_node,
    resume_session_node,
    retrieve_memory_node,
    route_with_model_node,
    run_domain_tool_node,
    search_docs_node,
)
from apps.lang.graph.state import LangGraphState


def build_checkpointer():
    if not getattr(settings, "LANGGRAPH_SQLITE_CHECKPOINT_ENABLED", False):
        from langgraph.checkpoint.memory import InMemorySaver

        return InMemorySaver()

    try:
        from langgraph.checkpoint.sqlite import SqliteSaver

        checkpoint_path = settings.DATA_DIR / "lang_checkpoints.sqlite"
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        return SqliteSaver.from_conn_string(str(checkpoint_path))
    except Exception:
        from langgraph.checkpoint.memory import InMemorySaver

        return InMemorySaver()


def build_lang_graph():
    builder = StateGraph(LangGraphState)

    builder.add_node("resume_session", resume_session_node)
    builder.add_node("route_with_model", route_with_model_node)
    builder.add_node("clarify_user", clarify_node)
    builder.add_node("search_docs", search_docs_node)
    builder.add_node("retrieve_memory", retrieve_memory_node)
    builder.add_node("run_domain_tool", run_domain_tool_node)
    builder.add_node("chat_response", chat_node)
    builder.add_node("memory_agent", memory_agent_node)
    builder.add_node("done", passthrough_node)

    builder.add_edge(START, "resume_session")
    builder.add_conditional_edges(
        "resume_session",
        decide_after_resume,
        {
            "done": "done",
            "route": "route_with_model",
        },
    )
    builder.add_conditional_edges(
        "route_with_model",
        decide_after_routing,
        {
            "done": "done",
            "clarify": "clarify_user",
            "docs": "search_docs",
            "memory": "retrieve_memory",
            "tool": "run_domain_tool",
            "chat": "chat_response",
        },
    )

    builder.add_edge("clarify_user", "memory_agent")
    builder.add_edge("search_docs", "memory_agent")
    builder.add_edge("retrieve_memory", "memory_agent")
    builder.add_edge("run_domain_tool", "memory_agent")
    builder.add_edge("chat_response", "memory_agent")
    builder.add_edge("memory_agent", "done")
    builder.add_edge("done", END)

    return builder.compile(checkpointer=build_checkpointer())


lang_graph = build_lang_graph()

__all__ = ["build_checkpointer", "build_lang_graph", "lang_graph"]
