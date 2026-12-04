"""Zero-Data Cloud Escalation utilities.

Ensures that when a query escalates to a cloud LLM (e.g., Gemini), ONLY structural
schema metadata (table/column names, types, FKs) and sanitized SQL/questions are sent—
never live database row data, sample values, or prior query result summaries.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

_SAMPLE_VALUES_PATTERN = re.compile(r"\s*\[values:[^\]]*\]")
_SINGLE_QUOTED_STR = re.compile(r"'(?:''|[^'])*'")


def allow_cloud_data_synthesis() -> bool:
    """Return True only if the user explicitly opted into sending result rows to cloud LLMs."""
    val = (os.getenv("ALLOW_CLOUD_DATA_SYNTHESIS", "false") or "false").strip().lower()
    return val in ("1", "true", "yes", "on")


def sanitize_schema_for_cloud(schema_text: str) -> str:
    """Strip live sampled column values from schema text before sending to a cloud model."""
    return _SAMPLE_VALUES_PATTERN.sub("", schema_text or "")


def sanitize_sql_literals(sql: str) -> str:
    """Redact string literals in SQL snippets when sharing prior context with cloud models."""
    return _SINGLE_QUOTED_STR.sub("'<REDACTED>'", sql or "")


def sanitize_history_for_cloud(
    history: Optional[List[Dict[str, str]]],
) -> List[Dict[str, str]]:
    """
    Strip result summaries and redact SQL string literals from chat history
    before sending context to a cloud LLM.
    """
    if not history:
        return []
    sanitized: List[Dict[str, str]] = []
    for turn in history:
        sanitized.append(
            {
                "question": turn.get("question", ""),
                "sql": sanitize_sql_literals(turn.get("sql", "")),
                # Intentionally omit 'summary' because it may contain real row values
            }
        )
    return sanitized


def sanitize_error_for_cloud(error_text: str) -> str:
    """Redact potential row/key literal values from PostgreSQL error messages."""
    if not error_text:
        return ""
    # PostgreSQL DETAIL lines often include failing row values like Key (col)=(val)
    cleaned = re.sub(r"DETAIL:.*", "DETAIL: <redacted>", error_text, flags=re.IGNORECASE)
    return cleaned


def summarize_results_deterministically(
    question: str,
    sql: Optional[str],
    rows: List[Dict[str, Any]],
) -> str:
    """
    Produce a safe local summary without calling any cloud LLM when Ollama is offline
    and ALLOW_CLOUD_DATA_SYNTHESIS=false.
    """
    total = len(rows)
    if total == 0:
        return (
            "Query executed locally and returned **0 rows**. "
            "(Zero-Data Cloud Privacy is active: no row data was sent to Gemini.)"
        )

    cols = list(rows[0].keys())
    if total == 1 and len(cols) <= 4:
        kv = ", ".join(f"**{k}**: `{rows[0][k]}`" for k in cols)
        return (
            f"Query succeeded locally (1 row): {kv}.\n\n"
            "*(Synthesized locally without sending row data to the cloud.)*"
        )

    return (
        f"Query succeeded locally and returned **{total} rows** across **{len(cols)} columns** "
        f"(`{', '.join(cols[:8])}{'...' if len(cols) > 8 else ''}`). "
        "Review the interactive table and charts below.\n\n"
        "*(Zero-Data Cloud Privacy is active: raw rows were kept local because local Ollama was unavailable for prose synthesis.)*"
    )
