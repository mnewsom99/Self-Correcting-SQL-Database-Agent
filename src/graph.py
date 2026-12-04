"""LangGraph workflow wiring intent routing, SQL guardrails, self-correction, and escalation."""

from __future__ import annotations

import os
from typing import Any, Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from src.nodes import (
    classify_intent,
    execute_query_node,
    fix_query,
    format_answer,
    generate_query,
    validate_query,
)
from src.state import AgentState


def _max_total_attempts() -> int:
    return int(os.getenv("MAX_TOTAL_ATTEMPTS", "4"))


def route_intent(state: AgentState) -> str:
    if state.get("intent") in ("chitchat", "schema_qa", "clarify"):
        return "format_answer"
    return "generate_query"


def route_validation(state: AgentState) -> str:
    if state.get("error"):
        if state.get("attempts", 0) < _max_total_attempts():
            return "fix_query"
        return "format_answer"
    return "execute_query"


def route_execution(state: AgentState) -> str:
    if state.get("error"):
        if state.get("attempts", 0) < _max_total_attempts():
            return "fix_query"
        return "format_answer"
    return "format_answer"


def build_graph(checkpointer: Optional[Any] = None):
    """Build and compile the Self-Correcting SQL Agent StateGraph."""
    workflow = StateGraph(AgentState)

    workflow.add_node("classify_intent", classify_intent)
    workflow.add_node("generate_query", generate_query)
    workflow.add_node("validate_query", validate_query)
    workflow.add_node("execute_query", execute_query_node)
    workflow.add_node("fix_query", fix_query)
    workflow.add_node("format_answer", format_answer)

    workflow.set_entry_point("classify_intent")

    workflow.add_conditional_edges(
        "classify_intent",
        route_intent,
        {
            "format_answer": "format_answer",
            "generate_query": "generate_query",
        },
    )

    workflow.add_edge("generate_query", "validate_query")
    workflow.add_edge("fix_query", "validate_query")

    workflow.add_conditional_edges(
        "validate_query",
        route_validation,
        {
            "fix_query": "fix_query",
            "execute_query": "execute_query",
            "format_answer": "format_answer",
        },
    )

    workflow.add_conditional_edges(
        "execute_query",
        route_execution,
        {
            "fix_query": "fix_query",
            "format_answer": "format_answer",
        },
    )

    workflow.add_edge("format_answer", END)

    return workflow.compile(checkpointer=checkpointer)


# Default compiled graph with in-memory session checkpointer
memory = MemorySaver()
graph = build_graph(checkpointer=memory)
