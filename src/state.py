"""LangGraph state definition for the Self-Correcting SQL Database Agent."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict


class AgentState(TypedDict, total=False):
    # Input & context
    question: str
    schema: str
    selected_tables: List[str]
    allowed_tables: List[str]
    chat_history: List[Dict[str, str]]  # recent turns: [{"question": ..., "sql": ..., "summary": ...}]

    # Routing & model preferences
    routing_mode: str          # "auto", "local_only", "cloud_only"
    ollama_model: Optional[str]
    gemini_model: Optional[str]
    db_dialect: Optional[str]  # "postgres", "oracle", "mssql"
    fast_mode: bool
    intent: str                # "sql_query", "schema_qa", "clarify", or "chitchat"

    # SQL generation & verification
    query: Optional[str]
    reasoning: Optional[str]
    seen_queries: List[str]    # normalized SQL fingerprints to detect loops
    error_history: List[str]   # accumulated errors across retry attempts
    result: Optional[Any]
    error: Optional[str]
    attempts: int
    reflection_used: bool
    cache_hit: bool

    # Telemetry & privacy-preserving escalation tracking
    active_provider: Optional[str]   # "ollama" or "gemini"
    active_model: Optional[str]
    escalated: bool
    escalation_reason: Optional[str]
    cloud_data_redacted: bool
    learned_rule: Optional[Dict[str, str]]
    latency_ms: int

    # Final output
    answer: Optional[str]
