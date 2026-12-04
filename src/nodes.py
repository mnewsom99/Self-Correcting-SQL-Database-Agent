"""LangGraph node implementations with local-first routing, schema pruning, and zero-data cloud escalation."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Optional

from src.db import (
    execute_query,
    explain_query,
    get_db_schema,
    get_schema_summary,
    get_table_names,
    get_table_row_counts,
    select_relevant_tables,
)
from src.guardrails import (
    SQLValidationError,
    normalize_sql_fingerprint,
    strip_markdown_fences,
    validate_and_normalize_sql,
)
from src.knowledge import learn_from_correction, retrieve_relevant_knowledge
from src.llm_router import check_ollama_health, get_llm_router
from src.privacy import (
    allow_cloud_data_synthesis,
    sanitize_error_for_cloud,
    sanitize_history_for_cloud,
    sanitize_schema_for_cloud,
    summarize_results_deterministically,
)
from src.query_cache import get_cached_query, save_cached_query
from src.reports import get_domain_context_path, get_few_shot_examples
from src.state import AgentState

logger = logging.getLogger(__name__)

_CHITCHAT_PATTERNS = re.compile(
    r"^\s*(hi|hello|hey|good\s+(morning|afternoon|evening)|thanks?|thank\s+you|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|help)\s*[!?.]*\s*$",
    re.IGNORECASE,
)

_SCHEMA_QA_PATTERNS = re.compile(
    r"^\s*(what\s+tables|list\s+(all\s+)?(the\s+)?tables|show\s+(me\s+)?(the\s+)?(tables|schemas)|"
    r"what\s+schemas|what\s+is\s+in\s+(this|the)\s+database|describe\s+the\s+(database|schema))\b",
    re.IGNORECASE,
)

_AMBIGUOUS_PATTERNS = re.compile(
    r"^\s*(show\s+)?(our\s+|the\s+)?(top\s+performers|best\s+employees|worst\s+clients|"
    r"best\s+clients|how\s+are\s+we\s+doing|company\s+performance)\s*[?!.]*\s*$",
    re.IGNORECASE,
)


def _load_domain_context() -> str:
    """Load optional semantic glossary / business rules from the active profile."""
    ctx_path = get_domain_context_path()
    if ctx_path.exists():
        try:
            text = ctx_path.read_text(encoding="utf-8").strip()
            if text:
                return f"\n\nDomain Business Rules & Glossary:\n{text}"
        except Exception:
            pass
    return ""


def _format_chat_history(
    history: Optional[list[dict[str, str]]],
    max_turns: int = 3,
    for_cloud: bool = False,
) -> str:
    """Format recent conversation turns; strip summaries & literals if bound for cloud."""
    if not history:
        return ""
    safe_history = sanitize_history_for_cloud(history) if for_cloud else history
    recent = safe_history[-max_turns:]
    lines = ["Recent Conversation Context (use for follow-up questions):"]
    for idx, turn in enumerate(recent, 1):
        q = turn.get("question", "")
        sql = turn.get("sql", "")
        lines.append(f"{idx}. User asked: {q}")
        if sql:
            lines.append(f"   Executed SQL: {sql}")
    return "\n" + "\n".join(lines) + "\n"


def _format_few_shot(question: str) -> str:
    """Retrieve and format up to 3 relevant golden examples for few-shot prompting."""
    examples = get_few_shot_examples(question, k=3)
    if not examples:
        return ""
    lines = ["Reference SQL Examples (follow these schema.table naming and join conventions):"]
    for ex_q, ex_sql in examples:
        lines.append(f"- Question: {ex_q}\n  SQL: {ex_sql}")
    return "\n" + "\n".join(lines) + "\n"


def _parse_sql_response(raw_text: str) -> tuple[str, str]:
    """
    Parse structured JSON {"reasoning": ..., "sql": ...} from LLM output,
    falling back gracefully to raw SQL extraction if the model didn't return JSON.
    """
    cleaned = strip_markdown_fences(raw_text)
    if cleaned.startswith("{"):
        try:
            obj = json.loads(cleaned)
            if isinstance(obj, dict) and obj.get("sql"):
                return (
                    str(obj.get("reasoning") or "").strip(),
                    strip_markdown_fences(str(obj["sql"])),
                )
        except json.JSONDecodeError:
            pass

    match = re.search(r"\{.*\"sql\"\s*:\s*\".*\}", cleaned, re.DOTALL)
    if match:
        try:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict) and obj.get("sql"):
                return (
                    str(obj.get("reasoning") or "").strip(),
                    strip_markdown_fences(str(obj["sql"])),
                )
        except json.JSONDecodeError:
            pass

    return ("", cleaned)


def classify_intent(state: AgentState) -> dict[str, Any]:
    """Fast intent router: separates chitchat, schema Q&A, clarifying questions, and SQL queries."""
    question = (state.get("question") or "").strip()
    if _CHITCHAT_PATTERNS.match(question):
        return {"intent": "chitchat"}
    if _SCHEMA_QA_PATTERNS.match(question):
        return {"intent": "schema_qa"}
    if _AMBIGUOUS_PATTERNS.match(question):
        return {"intent": "clarify"}
    return {"intent": "sql_query"}


def generate_query(state: AgentState) -> dict[str, Any]:
    """Generate a read-only SQL query using query cache, pruned schema, and local-first routing."""
    attempt = state.get("attempts", 0) + 1
    logger.info("[Node: generate_query] Attempt %d", attempt)

    allowed_tables = state.get("allowed_tables") or get_table_names()

    # Check exact/normalized query cache on first attempt when not a follow-up turn
    if attempt == 1 and not state.get("chat_history"):
        cached = get_cached_query(state["question"])
        if cached:
            logger.info("[Node: generate_query] Query cache hit!")
            return {
                "query": cached["sql"],
                "reasoning": cached.get("reasoning") or "Retrieved from verified query cache.",
                "attempts": 1,
                "selected_tables": cached.get("selected_tables") or allowed_tables,
                "allowed_tables": allowed_tables,
                "error": None,
                "cache_hit": True,
                "active_provider": "cache",
                "active_model": "query_cache",
                "escalated": False,
                "cloud_data_redacted": False,
                "latency_ms": state.get("latency_ms", 0),
            }
    if state.get("schema"):
        schema = state["schema"]
        selected_tables = state.get("selected_tables") or allowed_tables
    else:
        if len(allowed_tables) > 12:
            selected_tables = select_relevant_tables(state["question"], max_tables=12)
            schema = get_db_schema(selected_tables=selected_tables)
        else:
            selected_tables = allowed_tables
            schema = get_db_schema()

    routing_mode = (state.get("routing_mode") or os.getenv("LLM_ROUTING_MODE", "auto")).strip().lower()
    is_cloud_target = routing_mode == "cloud_only"

    prompt_schema = sanitize_schema_for_cloud(schema) if is_cloud_target else schema
    domain_ctx = _load_domain_context()
    knowledge_ctx = retrieve_relevant_knowledge(state["question"], selected_tables=selected_tables)
    few_shot_ctx = _format_few_shot(state["question"])
    history_ctx = _format_chat_history(state.get("chat_history"), for_cloud=is_cloud_target)

    dialect = (state.get("db_dialect") or os.getenv("DB_DIALECT", "postgres") or "postgres").strip().lower()
    dialect_label = {"postgres": "PostgreSQL", "oracle": "Oracle SQL", "mssql": "SQL Server T-SQL"}.get(dialect, "PostgreSQL")

    system_prompt = (
        f"You are an expert {dialect_label} analyst. Given the database schema, "
        f"write a single, safe, read-only {dialect_label} SELECT query that answers the user's question.\n"
        "Rules:\n"
        "- ONLY write SELECT or WITH ... SELECT queries. Never write INSERT, UPDATE, DELETE, DROP, or ALTER.\n"
        "- Always use schema-qualified table names (e.g., hr.employees, sales.orders) when schemas are shown.\n"
        "- Use exact table names, column names, and categorical values shown in the schema.\n"
        "- Use case-insensitive matching (ILIKE in Postgres, LOWER() LIKE LOWER() in Oracle) when appropriate.\n"
        "- Respond ONLY with valid JSON containing two keys: "
        '{"reasoning": "brief 1-sentence plan", "sql": "raw SELECT query"}.'
    )

    user_prompt = (
        f"Database Schema (Relevant Tables):\n{prompt_schema}"
        f"{domain_ctx}"
        f"{knowledge_ctx}"
        f"{few_shot_ctx}"
        f"{history_ctx}\n"
        f"User Question: {state['question']}\n\n"
        'Return JSON {"reasoning": "...", "sql": "..."}:'
    )

    router = get_llm_router()
    resp = router.invoke(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        routing_mode=state.get("routing_mode"),
        ollama_model=state.get("ollama_model"),
        gemini_model=state.get("gemini_model"),
        temperature=0.0,
        json_mode=True,
    )

    reasoning, query = _parse_sql_response(resp.content)

    return {
        "query": query,
        "reasoning": reasoning,
        "attempts": attempt,
        "schema": schema,
        "selected_tables": selected_tables,
        "allowed_tables": allowed_tables,
        "error": None,
        "active_provider": resp.provider,
        "active_model": resp.model,
        "escalated": bool(state.get("escalated")) or resp.escalated,
        "escalation_reason": resp.escalation_reason or state.get("escalation_reason"),
        "cloud_data_redacted": bool(state.get("cloud_data_redacted")) or (resp.provider == "gemini"),
        "latency_ms": state.get("latency_ms", 0) + resp.latency_ms,
    }


def validate_query(state: AgentState) -> dict[str, Any]:
    """
    Deterministic verification gate:
    1. sqlglot AST check (single statement, read-only, multi-schema allowlist, default LIMIT)
    2. Repeated-query loop detection (triggers escalation)
    3. PostgreSQL EXPLAIN dry-run check
    """
    raw_query = state.get("query") or ""
    allowed_tables = state.get("allowed_tables")
    seen_queries = list(state.get("seen_queries") or [])
    error_history = list(state.get("error_history") or [])

    dialect = state.get("db_dialect")
    try:
        normalized_sql = validate_and_normalize_sql(
            raw_query,
            allowed_tables=allowed_tables if allowed_tables else None,
            dialect=dialect,
        )
    except SQLValidationError as exc:
        err_msg = f"SQL Guardrail Error: {exc}"
        logger.warning("[Node: validate_query] Guardrail blocked query: %s", exc)
        error_history.append(err_msg)
        return {
            "error": err_msg,
            "error_history": error_history,
            "seen_queries": seen_queries,
        }

    fingerprint = normalize_sql_fingerprint(normalized_sql)
    if fingerprint in seen_queries:
        err_msg = (
            "Repeated identical SQL query detected. Rewrite the query using a different "
            "approach, column, or join path."
        )
        logger.warning("[Node: validate_query] Repeated failing SQL detected; triggering escalation.")
        error_history.append(err_msg)
        return {
            "query": normalized_sql,
            "error": err_msg,
            "error_history": error_history,
            "seen_queries": seen_queries,
            "escalation_reason": "repeated_sql",
        }
    seen_queries.append(fingerprint)

    try:
        if dialect:
            explain_query(normalized_sql, dialect=dialect)
        else:
            explain_query(normalized_sql)
    except Exception as exc:
        err_msg = f"PostgreSQL EXPLAIN Error: {exc}"
        logger.warning("[Node: validate_query] EXPLAIN failed: %s", exc)
        error_history.append(err_msg)
        return {
            "query": normalized_sql,
            "error": err_msg,
            "error_history": error_history,
            "seen_queries": seen_queries,
        }

    return {
        "query": normalized_sql,
        "error": None,
        "seen_queries": seen_queries,
        "error_history": error_history,
    }


def execute_query_node(state: AgentState) -> dict[str, Any]:
    """Execute the validated read-only SQL query and optionally trigger 1-shot 0-row reflection."""
    query = state.get("query")
    if not query:
        return {"error": "No query generated."}

    dialect = state.get("db_dialect")
    error_history = list(state.get("error_history") or [])
    try:
        execution_result = execute_query(query, dialect=dialect) if dialect else execute_query(query)
        rows = execution_result.get("rows") or []

        # Cardinality Sanity Check: catch inflated counts caused by subtle join fan-out
        if rows:
            row_counts = get_table_row_counts()
            emp_cap = row_counts.get("hr.employees") or row_counts.get("employees") or 0
            cli_cap = row_counts.get("crm.clients") or row_counts.get("clients") or 0
            for r in rows[:10]:
                for col_k, val in r.items():
                    if not isinstance(val, (int, float)):
                        continue
                    ck = col_k.lower()
                    if emp_cap and any(t in ck for t in ("headcount", "employee_count", "active_employees")) and val > emp_cap * 2:
                        err_msg = (
                            f"Sanity Check Error: '{col_k}' returned {val}, which exceeds total employees ({emp_cap}). "
                            "Pre-aggregate each fact table in its own separate CTE before joining."
                        )
                        error_history.append(err_msg)
                        return {"result": execution_result, "error": err_msg, "error_history": error_history}
                    if cli_cap and any(t in ck for t in ("client_count", "customer_count")) and val > cli_cap * 2:
                        err_msg = (
                            f"Sanity Check Error: '{col_k}' returned {val}, which exceeds total clients ({cli_cap}). "
                            "Pre-aggregate each fact table in its own separate CTE before joining."
                        )
                        error_history.append(err_msg)
                        return {"result": execution_result, "error": err_msg, "error_history": error_history}

        if (
            len(rows) == 0
            and not state.get("reflection_used", False)
            and re.search(r"\bWHERE\b", query, re.IGNORECASE)
            and "'" in query
        ):
            logger.info("[Node: execute_query] 0 rows returned with string filter; reflecting once.")
            err_msg = (
                "Query executed successfully but returned 0 rows. "
                "Double-check string literal casing/values against the schema sample values "
                "or use ILIKE for partial/case-insensitive matching."
            )
            error_history.append(err_msg)
            return {
                "result": execution_result,
                "reflection_used": True,
                "error": err_msg,
                "error_history": error_history,
            }

        learned = None
        if error_history or state.get("escalated"):
            learned = learn_from_correction(
                question=state.get("question", ""),
                error_history=error_history,
                fixed_sql=query,
                reasoning=state.get("reasoning") or "",
                escalated=bool(state.get("escalated")),
                escalation_reason=state.get("escalation_reason") or "",
            )

        # Save to query cache on clean execution when not a follow-up turn
        if not state.get("cache_hit") and not state.get("chat_history") and rows:
            save_cached_query(
                question=state.get("question", ""),
                sql=query,
                reasoning=state.get("reasoning") or "",
                selected_tables=state.get("selected_tables"),
            )

        return {
            "result": execution_result,
            "error": None,
            "learned_rule": learned,
            "latency_ms": state.get("latency_ms", 0) + int(execution_result.get("latency_ms", 0)),
        }
    except Exception as exc:
        err_msg = str(exc)
        logger.warning("[Node: execute_query] Execution error: %s", err_msg)
        error_history.append(err_msg)
        return {"error": err_msg, "error_history": error_history}


def fix_query(state: AgentState) -> dict[str, Any]:
    """
    Self-correction node: rewrites failing SQL.
    Automatically escalates from local Ollama to Gemini (schema/SQL only — zero row data)
    when local retries are exhausted or a repeated SQL loop is detected.
    """
    attempt = state.get("attempts", 0) + 1
    local_max = int(os.getenv("LOCAL_MAX_ATTEMPTS", "2"))

    escalation_reason = state.get("escalation_reason")
    should_escalate = (
        bool(state.get("escalated"))
        or state.get("attempts", 0) >= local_max
        or escalation_reason == "repeated_sql"
    )
    if should_escalate and not escalation_reason:
        escalation_reason = "local_retries_exhausted"

    routing_mode = (state.get("routing_mode") or os.getenv("LLM_ROUTING_MODE", "auto")).strip().lower()
    is_cloud_target = (should_escalate and routing_mode == "auto") or routing_mode == "cloud_only"

    logger.info(
        "[Node: fix_query] Attempt %d (force_cloud=%s, reason=%s, zero_data_redaction=%s)",
        attempt,
        should_escalate,
        escalation_reason,
        is_cloud_target,
    )

    schema = state.get("schema", "")
    # If the error mentions an unknown table/relation, re-expand relevant tables
    err_text = state.get("error", "") or ""
    if "does not exist" in err_text.lower() and len(state.get("allowed_tables") or []) > 12:
        expanded = select_relevant_tables(f"{state['question']} {err_text}", max_tables=16)
        schema = get_db_schema(selected_tables=expanded)

    prompt_schema = sanitize_schema_for_cloud(schema) if is_cloud_target else schema
    prompt_err = sanitize_error_for_cloud(err_text) if is_cloud_target else err_text
    domain_ctx = _load_domain_context()
    knowledge_ctx = retrieve_relevant_knowledge(state["question"], selected_tables=state.get("selected_tables"))
    few_shot_ctx = _format_few_shot(state["question"])
    history_ctx = _format_chat_history(state.get("chat_history"), for_cloud=is_cloud_target)

    prior_errors = state.get("error_history") or []
    err_history_txt = ""
    if len(prior_errors) > 1:
        cleaned_errs = [
            sanitize_error_for_cloud(e) if is_cloud_target else e
            for e in prior_errors[:-1]
        ]
        err_history_txt = "\nEarlier Errors:\n- " + "\n- ".join(cleaned_errs[-3:]) + "\n"

    system_prompt = (
        "You are an expert PostgreSQL analyst. A previously generated SQL query failed validation, "
        "execution, or returned unexpected empty results.\n"
        "Analyze the error carefully against the database schema and produce a corrected, single, "
        "read-only PostgreSQL SELECT query using schema-qualified table names.\n"
        'Respond ONLY with valid JSON: {"reasoning": "what was fixed", "sql": "corrected SELECT query"}.'
    )

    user_prompt = (
        f"Database Schema:\n{prompt_schema}"
        f"{domain_ctx}"
        f"{knowledge_ctx}"
        f"{few_shot_ctx}"
        f"{history_ctx}\n"
        f"User Question: {state['question']}\n\n"
        f"Previous SQL Query:\n{state.get('query', '')}\n\n"
        f"Error / Feedback:\n{prompt_err}"
        f"{err_history_txt}\n"
        'Return JSON {"reasoning": "...", "sql": "..."}:'
    )

    router = get_llm_router()
    resp = router.invoke(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        force_cloud=should_escalate,
        escalation_reason=escalation_reason,
        routing_mode=state.get("routing_mode"),
        ollama_model=state.get("ollama_model"),
        gemini_model=state.get("gemini_model"),
        temperature=0.0,
        json_mode=True,
    )

    reasoning, fixed_query = _parse_sql_response(resp.content)

    return {
        "query": fixed_query,
        "reasoning": reasoning,
        "schema": schema,
        "attempts": attempt,
        "error": None,
        "active_provider": resp.provider,
        "active_model": resp.model,
        "escalated": bool(state.get("escalated")) or resp.escalated,
        "escalation_reason": resp.escalation_reason or escalation_reason,
        "cloud_data_redacted": bool(state.get("cloud_data_redacted")) or (resp.provider == "gemini"),
        "latency_ms": state.get("latency_ms", 0) + resp.latency_ms,
    }


def format_answer(state: AgentState) -> dict[str, Any]:
    """
    Synthesize a clear natural-language answer.
    PRIVACY GUARANTEE: By default (ALLOW_CLOUD_DATA_SYNTHESIS=false), raw query rows
    are NEVER sent to Gemini—even if Gemini was used to generate/fix the SQL.
    Local Ollama handles data synthesis, or falls back to deterministic local stats.
    """
    intent = state.get("intent", "sql_query")

    if intent == "clarify":
        return {
            "answer": (
                "Your question could mean a few different metrics. Could you clarify which one you want?\n\n"
                "- **Sales / Revenue:** e.g. *\"Top 10 sales reps by total sales revenue in 2026\"* or *\"Top 10 clients by gross margin\"*\n"
                "- **HR Performance:** e.g. *\"Top 15 employees by performance review rating\"*\n"
                "- **Client Risk / AR:** e.g. *\"Top 10 clients by overdue invoice balance or SLA-breached tickets\"*"
            )
        }

    if intent == "schema_qa":
        summary = get_schema_summary()
        lines = ["Here are the available schemas and tables in the connected database:\n"]
        for schema_name, tbls in summary.items():
            short_names = [t.split(".")[-1] for t in tbls]
            lines.append(f"- **`{schema_name}`** ({len(tbls)} tables): {', '.join(f'`{n}`' for n in short_names)}")
        lines.append("\nAsk any question across these domains (e.g., clients, employees, payroll, inventory, or sales).")
        return {"answer": "\n".join(lines)}

    if intent == "chitchat":
        router = get_llm_router()
        system_prompt = (
            "You are a local-first Enterprise SQL Database Assistant. Reply briefly and warmly, and let the user "
            "know they can ask natural-language questions about clients, contracts, employees, timesheets, "
            "payroll, inventory, purchase orders, or sales & invoices."
        )
        resp = router.invoke(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": state["question"]},
            ],
            force_cloud=False,
            routing_mode=state.get("routing_mode"),
            ollama_model=state.get("ollama_model"),
            gemini_model=state.get("gemini_model"),
            temperature=0.1,
        )
        return {
            "answer": resp.content,
            "active_provider": resp.provider,
            "active_model": resp.model,
            "latency_ms": state.get("latency_ms", 0) + resp.latency_ms,
        }

    if state.get("error") and not (
        state.get("reflection_used") and isinstance(state.get("result"), dict)
    ):
        router = get_llm_router()
        system_prompt = (
            "You are a helpful database assistant. You were unable to run a valid SQL query to answer "
            "the user's question after multiple attempts. Politely explain what went wrong and suggest "
            "how the user could rephrase their question."
        )
        user_prompt = (
            f"User Question: {state['question']}\n"
            f"Last Attempted SQL: {state.get('query')}\n"
            f"Error: {state.get('error')}\n"
        )
        resp = router.invoke(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            force_cloud=bool(state.get("escalated")),
            escalation_reason=state.get("escalation_reason"),
            routing_mode=state.get("routing_mode"),
            ollama_model=state.get("ollama_model"),
            gemini_model=state.get("gemini_model"),
            temperature=0.1,
        )
        return {
            "answer": resp.content,
            "active_provider": resp.provider,
            "active_model": resp.model,
            "escalated": bool(state.get("escalated")) or resp.escalated,
            "escalation_reason": resp.escalation_reason or state.get("escalation_reason"),
            "latency_ms": state.get("latency_ms", 0) + resp.latency_ms,
        }

    # Successful query result synthesis — Fast Mode or Zero-Data Cloud Privacy
    result = state.get("result") or {}
    rows = result.get("rows") or []
    total_rows = len(rows)

    if state.get("fast_mode"):
        return {
            "answer": summarize_results_deterministically(state["question"], state.get("query"), rows),
        }

    if not allow_cloud_data_synthesis():
        # Force local Ollama for data synthesis if online; otherwise summarize deterministically
        ollama_online, _ = check_ollama_health()
        if not ollama_online:
            return {
                "answer": summarize_results_deterministically(state["question"], state.get("query"), rows),
                "cloud_data_redacted": True,
            }
        synth_routing_mode = "local_only"
        synth_force_cloud = False
    else:
        synth_routing_mode = state.get("routing_mode")
        synth_force_cloud = bool(state.get("escalated"))

    preview_rows = rows[:50]
    truncated_note = (
        f"\n(Showing first 50 of {total_rows} total rows; full table is available in the UI below.)"
        if total_rows > 50
        else ""
    )

    system_prompt = (
        "You are a helpful database analyst assistant. Formulate a clear, concise natural-language "
        "answer to the user's question based strictly on the executed SQL query and results. "
        "Highlight key numbers and insights without hallucinating data."
    )
    user_prompt = (
        f"User Question: {state['question']}\n"
        f"Executed SQL Query: {state.get('query')}\n"
        f"Total Rows Returned: {total_rows}\n"
        f"Query Results:\n{json.dumps(preview_rows, default=str)}{truncated_note}\n"
    )

    try:
        router = get_llm_router()
        resp = router.invoke(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            force_cloud=synth_force_cloud,
            escalation_reason=state.get("escalation_reason"),
            routing_mode=synth_routing_mode,
            ollama_model=state.get("ollama_model"),
            gemini_model=state.get("gemini_model"),
            temperature=0.1,
        )
        return {
            "answer": resp.content,
            # Preserve escalated telemetry if SQL was escalated to Gemini
            "active_provider": state.get("active_provider") or resp.provider,
            "active_model": state.get("active_model") or resp.model,
            "escalated": bool(state.get("escalated")) or resp.escalated,
            "escalation_reason": state.get("escalation_reason") or resp.escalation_reason,
            "cloud_data_redacted": bool(state.get("cloud_data_redacted")) or not allow_cloud_data_synthesis(),
            "latency_ms": state.get("latency_ms", 0) + resp.latency_ms,
        }
    except Exception:
        # Safe local fallback if local synthesis fails
        return {
            "answer": summarize_results_deterministically(state["question"], state.get("query"), rows),
            "cloud_data_redacted": True,
        }
