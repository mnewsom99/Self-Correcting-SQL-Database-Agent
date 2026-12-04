"""Persistent exact/normalized question-to-SQL cache for instant repeat queries."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Dict, Optional

from src.reports import get_active_profile

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def get_cache_path(profile: Optional[str] = None) -> Path:
    prof = profile or get_active_profile()
    return _PROJECT_ROOT / "data" / f"query_cache_{prof}.json"


def normalize_question(question: str) -> str:
    """Normalize a natural-language question for cache lookup."""
    cleaned = re.sub(r"[^\w\s]", " ", (question or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def load_query_cache(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    cache_path = path or get_cache_path()
    if not cache_path.exists():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def get_cached_query(question: str, path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Return cached {sql, reasoning, selected_tables} if present, else None."""
    key = normalize_question(question)
    if not key:
        return None
    cache = load_query_cache(path)
    entry = cache.get(key)
    if isinstance(entry, dict) and entry.get("sql"):
        return entry
    return None


def save_cached_query(
    question: str,
    sql: str,
    reasoning: str = "",
    selected_tables: Optional[list[str]] = None,
    path: Optional[Path] = None,
) -> None:
    """Persist a verified (question -> SQL) entry to the local cache."""
    key = normalize_question(question)
    if not key or not sql:
        return
    cache_path = path or get_cache_path()
    cache = load_query_cache(cache_path)
    cache[key] = {
        "question": question.strip(),
        "sql": sql.strip(),
        "reasoning": (reasoning or "").strip(),
        "selected_tables": list(selected_tables or []),
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
