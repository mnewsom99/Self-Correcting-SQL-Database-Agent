"""5-column Database Knowledge store with targeted retrieval, auto-learning, and Excel/CSV I/O."""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

from src.llm_router import check_ollama_health, get_llm_router
from src.reports import get_profile_dir

KNOWLEDGE_COLUMNS = [
    "Category",
    "Identifier / Table Name",
    "Column(s) / Logic Rule",
    "Description / Purpose",
    "Notes",
]

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "of", "to", "for",
    "by", "with", "all", "show", "list", "how", "many", "what", "which", "who",
    "have", "has", "their", "from", "me", "please", "can", "you", "get", "find",
    "select", "from", "where", "join", "group", "order", "limit",
}


def get_knowledge_path(profile: Optional[str] = None) -> Path:
    """Return path to the active profile's database_knowledge.json."""
    return get_profile_dir(profile) / "database_knowledge.json"


def load_knowledge(path: Optional[Path] = None) -> List[Dict[str, str]]:
    """Load the 5-column Database Knowledge entries from disk."""
    kb_path = path or get_knowledge_path()
    if not kb_path.exists():
        return []
    try:
        data = json.loads(kb_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            normalized: List[Dict[str, str]] = []
            for row in data:
                if isinstance(row, dict):
                    normalized.append({col: str(row.get(col, "") or "").strip() for col in KNOWLEDGE_COLUMNS})
            return normalized
    except Exception:
        pass
    return []


def save_knowledge(entries: List[Dict[str, str]], path: Optional[Path] = None) -> None:
    """Persist the 5-column Database Knowledge entries to disk."""
    kb_path = path or get_knowledge_path()
    kb_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = [{col: str(e.get(col, "") or "").strip() for col in KNOWLEDGE_COLUMNS} for e in entries]
    kb_path.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")


def add_knowledge_entry(
    category: str,
    identifier: str,
    logic_rule: str,
    description: str,
    notes: str = "",
    path: Optional[Path] = None,
) -> bool:
    """
    Add a new 5-column entry if an identical (identifier, logic_rule) does not already exist.
    Returns True if added, False if duplicate.
    """
    entries = load_knowledge(path)
    norm_id = identifier.strip().lower()
    norm_rule = logic_rule.strip().lower()
    for existing in entries:
        if (
            existing.get("Identifier / Table Name", "").strip().lower() == norm_id
            and existing.get("Column(s) / Logic Rule", "").strip().lower() == norm_rule
        ):
            return False

    entries.append(
        {
            "Category": category.strip() or "Learned from Queries",
            "Identifier / Table Name": identifier.strip(),
            "Column(s) / Logic Rule": logic_rule.strip(),
            "Description / Purpose": description.strip(),
            "Notes": notes.strip(),
        }
    )
    save_knowledge(entries, path)
    return True


def _extract_tables_from_sql(sql: str) -> List[str]:
    matches = re.findall(r"\b([a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*)\b", (sql or "").lower())
    seen: list[str] = []
    for m in matches:
        if m not in seen:
            seen.append(m)
    return seen


def learn_from_correction(
    question: str,
    error_history: List[str],
    fixed_sql: str,
    reasoning: str = "",
    escalated: bool = False,
    escalation_reason: str = "",
    path: Optional[Path] = None,
) -> Optional[Dict[str, str]]:
    """
    Automatically extract and persist a Database Knowledge rule when self-correction
    or a cloud escalation resolves a query. Returns the newly added entry, or None if skipped/duplicate.
    """
    if (not error_history and not escalated) or not fixed_sql:
        return None

    last_err = error_history[-1] if error_history else ""
    tables = _extract_tables_from_sql(fixed_sql)
    identifier = ", ".join(tables[:3]) if tables else "General SQL"

    # Extract concise rule from common PostgreSQL/guardrail errors
    col_match = re.search(r"column\s+([a-z0-9_.]+)\s+does\s+not\s+exist", last_err, re.IGNORECASE)
    rel_match = re.search(r"relation\s+\"?([a-z0-9_.]+)\"?\s+does\s+not\s+exist", last_err, re.IGNORECASE)
    ambig_match = re.search(r"column\s+reference\s+\"?([a-z0-9_]+)\"?\s+is\s+ambiguous", last_err, re.IGNORECASE)

    if col_match:
        bad_col = col_match.group(1)
        logic_rule = f"Avoid '{bad_col}'; {reasoning or 'use exact schema column name'}"
        desc = f"Auto-learned column fix for: {question[:100]}"
    elif rel_match:
        bad_rel = rel_match.group(1)
        logic_rule = f"Do not reference '{bad_rel}'; use schema-qualified table ({identifier})"
        desc = f"Auto-learned table fix for: {question[:100]}"
    elif ambig_match:
        amb_col = ambig_match.group(1)
        logic_rule = f"Always qualify '{amb_col}' with table alias when joining"
        desc = f"Auto-learned disambiguation for: {question[:100]}"
    elif escalated:
        uses_cte = bool(re.search(r"^\s*WITH\b", fixed_sql, re.IGNORECASE))
        cte_hint = "Use CTEs + joins" if uses_cte else "SQL pattern"
        logic_rule = f"{cte_hint}: {(reasoning or fixed_sql).strip()[:160]}"
        desc = f"Learned from Gemini escalation ({escalation_reason or 'fallback'}): {question[:90]}"
    else:
        logic_rule = (reasoning or "Corrected SQL pattern").strip()[:160]
        desc = f"Auto-learned from query: {question[:100]}"

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if escalated and not last_err:
        notes = f"AUTO-LEARNED ({ts}) | Escalated to Gemini ({escalation_reason or 'fallback'})"
    elif escalated:
        notes = f"AUTO-LEARNED ({ts}) | Escalated ({escalation_reason or 'fallback'}) | Resolved: {last_err.splitlines()[0][:100]}"
    else:
        notes = f"AUTO-LEARNED ({ts}) | Resolved: {last_err.splitlines()[0][:120]}"

    category = "Learned from Escalation" if escalated else "Learned from Queries"
    added = add_knowledge_entry(
        category=category,
        identifier=identifier,
        logic_rule=logic_rule,
        description=desc,
        notes=notes,
        path=path,
    )
    if not added:
        return None
    return {
        "Category": category,
        "Identifier / Table Name": identifier,
        "Column(s) / Logic Rule": logic_rule,
        "Description / Purpose": desc,
        "Notes": notes,
    }


def retrieve_relevant_knowledge(
    question: str,
    selected_tables: Optional[Iterable[str]] = None,
    max_items: int = 10,
    path: Optional[Path] = None,
) -> str:
    """
    Return formatted knowledge rules relevant to the question and selected tables
    (plus any CRITICAL global rules).
    """
    entries = load_knowledge(path)
    if not entries:
        return ""

    q_tokens = set(re.findall(r"[a-z0-9_]+", (question or "").lower())) - _STOPWORDS
    table_set = {t.lower() for t in (selected_tables or [])}
    short_table_set = {t.split(".")[-1] for t in table_set}

    scored: list[tuple[int, Dict[str, str]]] = []
    for entry in entries:
        score = 0
        ident = entry.get("Identifier / Table Name", "").lower()
        cat = entry.get("Category", "").lower()
        notes = entry.get("Notes", "").lower()
        blob = " ".join(entry.values()).lower()
        blob_tokens = set(re.findall(r"[a-z0-9_]+", blob))

        if "critical" in notes or "system & integration" in cat or "fan-out" in blob:
            score += 5
        if any(t in ident for t in table_set) or any(st in ident for st in short_table_set):
            score += 4
        score += len(q_tokens & blob_tokens)

        if score > 0:
            scored.append((score, entry))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_entries = [e for _, e in scored[:max_items]]
    if not top_entries:
        return ""

    lines = ["Database Knowledge Rules (5-Column Semantic Layer):"]
    for e in top_entries:
        lines.append(
            f"- [{e['Category']}] {e['Identifier / Table Name']} | "
            f"Rule: {e['Column(s) / Logic Rule']} | "
            f"Purpose: {e['Description / Purpose']}"
            + (f" | Notes: {e['Notes']}" if e.get("Notes") else "")
        )
    return "\n" + "\n".join(lines) + "\n"


def knowledge_to_dataframe(path: Optional[Path] = None) -> pd.DataFrame:
    """Return the Database Knowledge entries as a 5-column DataFrame."""
    entries = load_knowledge(path)
    if not entries:
        return pd.DataFrame(columns=KNOWLEDGE_COLUMNS)
    return pd.DataFrame(entries, columns=KNOWLEDGE_COLUMNS)


def export_knowledge_excel_bytes(path: Optional[Path] = None) -> bytes:
    """Export the 5-column Database Knowledge as an Excel (.xlsx) workbook."""
    df = knowledge_to_dataframe(path)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Database Knowledge")
    return output.getvalue()


def export_knowledge_csv_bytes(path: Optional[Path] = None) -> bytes:
    """Export the 5-column Database Knowledge as CSV."""
    return knowledge_to_dataframe(path).to_csv(index=False).encode("utf-8")


def import_knowledge_file(file_bytes: bytes, filename: str, path: Optional[Path] = None) -> int:
    """Import rows from an uploaded .csv or .xlsx matching the 5-column format. Returns count added."""
    if filename.lower().endswith(".csv"):
        df = pd.read_csv(io.BytesIO(file_bytes))
    else:
        df = pd.read_excel(io.BytesIO(file_bytes))

    # Normalize column names case-insensitively
    col_map = {str(c).strip().lower(): c for c in df.columns}
    added_count = 0
    for _, row in df.iterrows():
        cat = str(row.get(col_map.get("category", ""), "") or "").strip()
        ident = str(row.get(col_map.get("identifier / table name", ""), "") or "").strip()
        rule = str(row.get(col_map.get("column(s) / logic rule", ""), "") or "").strip()
        desc = str(row.get(col_map.get("description / purpose", ""), "") or "").strip()
        notes = str(row.get(col_map.get("notes", ""), "") or "").strip()
        if not ident and not rule:
            continue
        if add_knowledge_entry(cat, ident, rule, desc, notes, path=path):
            added_count += 1
    return added_count


def learn_from_conversation(
    messages: List[Dict[str, Any]],
    path: Optional[Path] = None,
) -> List[Dict[str, str]]:
    """
    Review the conversation back-and-forth (questions, SQL, errors, and answer summaries)
    using the local LLM (preserving Zero-Data Privacy) and extract reusable 5-column
    Database Knowledge rules.
    """
    if not messages:
        return []

    transcript_lines: list[str] = []
    for msg in messages[-12:]:
        role = msg.get("role", "user")
        if role == "user":
            transcript_lines.append(f"User: {msg.get('content', '')}")
        else:
            if msg.get("is_dataframe") or msg.get("is_code"):
                continue
            ans = str(msg.get("content") or "")[:400]
            sql = str(msg.get("sql") or "")
            reasoning = str(msg.get("reasoning") or "")
            rows = msg.get("rows") or []
            cols = list(rows[0].keys()) if rows and isinstance(rows[0], dict) else []
            transcript_lines.append(f"Assistant Answer: {ans}")
            if sql:
                transcript_lines.append(f"Executed SQL: {sql}")
            if reasoning:
                transcript_lines.append(f"Plan/Fix: {reasoning}")
            if cols:
                transcript_lines.append(f"Result Columns ({len(rows)} rows): {', '.join(cols)}")

    transcript = "\n".join(transcript_lines).strip()
    if not transcript:
        return []

    existing = load_knowledge(path)
    existing_summary = "\n".join(
        f"- {e['Identifier / Table Name']}: {e['Column(s) / Logic Rule']}"
        for e in existing[-20:]
    )

    system_prompt = (
        "You are a Database Knowledge curator. Review the conversation between the user and the SQL agent, "
        "and extract up to 3 reusable, non-trivial database rules, join keys, KPI formulas, or gotchas learned.\n"
        "Respond ONLY with a valid JSON array of objects, each with these exact 5 keys:\n"
        '[{"Category": "...", "Identifier / Table Name": "...", "Column(s) / Logic Rule": "...", '
        '"Description / Purpose": "...", "Notes": "..."}]\n'
        "If nothing new or reusable was learned, return []."
    )
    user_prompt = (
        f"Existing Knowledge (do not duplicate):\n{existing_summary or 'None'}\n\n"
        f"Conversation Transcript:\n{transcript}\n\n"
        "Extract new 5-column Database Knowledge rules as JSON array:"
    )

    ollama_online, _ = check_ollama_health()
    router = get_llm_router()
    resp = router.invoke(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        routing_mode="local_only" if ollama_online else "auto",
        force_cloud=False,
        temperature=0.0,
        json_mode=True,
    )

    raw = (resp.content or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", raw)
        if raw.endswith("```"):
            raw = raw[:-3]
        raw = raw.strip()

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if not match:
            return []
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []

    if isinstance(parsed, dict):
        parsed = parsed.get("rules") or parsed.get("entries") or [parsed]
    if not isinstance(parsed, list):
        return []

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    added_rules: List[Dict[str, str]] = []
    for item in parsed[:3]:
        if not isinstance(item, dict):
            continue
        cat = str(item.get("Category") or "Learned from Conversation").strip()
        ident = str(item.get("Identifier / Table Name") or "").strip()
        rule = str(item.get("Column(s) / Logic Rule") or "").strip()
        desc = str(item.get("Description / Purpose") or "").strip()
        notes = str(item.get("Notes") or "").strip()
        if not ident or not rule:
            continue
        full_notes = f"LEARNED FROM CONVERSATION ({ts})" + (f" | {notes}" if notes else "")
        if add_knowledge_entry(cat, ident, rule, desc, full_notes, path=path):
            added_rules.append(
                {
                    "Category": cat,
                    "Identifier / Table Name": ident,
                    "Column(s) / Logic Rule": rule,
                    "Description / Purpose": desc,
                    "Notes": full_notes,
                }
            )
    return added_rules
