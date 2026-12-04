"""Profile-aware saved SQL reports, categorized user reports, and few-shot retrieval."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_PROFILES_DIR = _PROJECT_ROOT / "profiles"
CUSTOM_REPORTS_PATH = _PROJECT_ROOT / "data" / "saved_queries.json"

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "of", "to", "for",
    "by", "with", "all", "show", "list", "how", "many", "what", "which", "who",
    "have", "has", "their", "from", "me", "please", "can", "you", "get", "find",
}


def get_active_profile() -> str:
    """Return the active agent profile name (default: enterprise_erp)."""
    return (os.getenv("AGENT_PROFILE") or "enterprise_erp").strip()


def get_profile_dir(profile: Optional[str] = None) -> Path:
    """Return the directory path for the given or active profile."""
    return _PROFILES_DIR / (profile or get_active_profile())


def get_domain_context_path(profile: Optional[str] = None) -> Path:
    """Return schema_context.md path for the active profile, falling back to repo root."""
    prof_path = get_profile_dir(profile) / "schema_context.md"
    if prof_path.exists():
        return prof_path
    return _PROJECT_ROOT / "schema_context.md"


def load_profile_reports(profile: Optional[str] = None) -> Dict[str, Dict[str, str]]:
    """Load categorized golden SQL reports from the active profile's saved_reports.json."""
    reports_file = get_profile_dir(profile) / "saved_reports.json"
    if not reports_file.exists():
        return {}
    try:
        data = json.loads(reports_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                str(cat): {str(q): str(sql) for q, sql in items.items()}
                for cat, items in data.items()
                if isinstance(items, dict)
            }
    except Exception:
        pass
    return {}


def save_profile_reports(reports: Dict[str, Dict[str, str]], profile: Optional[str] = None) -> None:
    """Persist categorized profile reports to saved_reports.json."""
    reports_file = get_profile_dir(profile) / "saved_reports.json"
    reports_file.parent.mkdir(parents=True, exist_ok=True)
    cleaned = {cat: items for cat, items in reports.items() if items}
    reports_file.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")


# Backwards-compatible module-level reference
SAVED_REPORTS: Dict[str, Dict[str, str]] = load_profile_reports()


def _tokenize(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9_]+", (text or "").lower()))
    return tokens - _STOPWORDS


def load_categorized_custom_reports(path: Path = CUSTOM_REPORTS_PATH) -> Dict[str, Dict[str, str]]:
    """
    Load user-saved reports from disk, supporting both legacy flat {name: sql}
    and categorized {category: {name: sql}} formats.
    """
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        categorized: Dict[str, Dict[str, str]] = {}
        for key, val in data.items():
            if isinstance(val, dict):
                items = {str(k): str(v) for k, v in val.items()}
                if items:
                    categorized[str(key)] = items
            else:
                categorized.setdefault("Saved by You", {})[str(key)] = str(val)
        return categorized
    except Exception:
        return {}


def _save_categorized_custom_reports(
    reports: Dict[str, Dict[str, str]],
    path: Path = CUSTOM_REPORTS_PATH,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = {cat: items for cat, items in reports.items() if items}
    path.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")


def load_custom_reports(path: Path = CUSTOM_REPORTS_PATH) -> Dict[str, str]:
    """Load flattened {name: sql} user-saved golden queries from disk."""
    flat: Dict[str, str] = {}
    for items in load_categorized_custom_reports(path).values():
        flat.update(items)
    return flat


def save_custom_report(
    question: str,
    sql: str,
    category: str = "Saved by You",
    path: Path = CUSTOM_REPORTS_PATH,
) -> None:
    """Persist a verified (Name/Question, SQL) pair under the specified category."""
    cat = (category or "Saved by You").strip() or "Saved by You"
    existing = load_categorized_custom_reports(path)
    existing.setdefault(cat, {})[question.strip()] = sql.strip()
    _save_categorized_custom_reports(existing, path)


def update_report(
    old_category: str,
    old_name: str,
    new_category: str,
    new_name: str,
    new_sql: str,
    path: Path = CUSTOM_REPORTS_PATH,
    profile: Optional[str] = None,
) -> None:
    """Update, rename, or move any report (built-in profile or user-saved) to another category."""
    new_cat = (new_category or old_category).strip() or "Saved by You"
    clean_name = new_name.strip()
    clean_sql = new_sql.strip()

    prof_reports = load_profile_reports(profile)
    custom_reports = load_categorized_custom_reports(path)

    # Remove old entry from whichever store held it
    in_profile = old_category in prof_reports and old_name in prof_reports[old_category]
    if in_profile:
        del prof_reports[old_category][old_name]
        if new_cat in prof_reports and new_cat != "Saved by You":
            prof_reports[new_cat][clean_name] = clean_sql
            save_profile_reports(prof_reports, profile)
            return
        save_profile_reports(prof_reports, profile)

    if old_category in custom_reports and old_name in custom_reports[old_category]:
        del custom_reports[old_category][old_name]

    if new_cat in prof_reports and not (new_cat in custom_reports):
        prof_reports[new_cat][clean_name] = clean_sql
        save_profile_reports(prof_reports, profile)
    else:
        custom_reports.setdefault(new_cat, {})[clean_name] = clean_sql
    _save_categorized_custom_reports(custom_reports, path)


def delete_report(
    category: str,
    name: str,
    path: Path = CUSTOM_REPORTS_PATH,
    profile: Optional[str] = None,
) -> bool:
    """Delete a report from either the active profile or user-saved store."""
    removed = False
    prof_reports = load_profile_reports(profile)
    if category in prof_reports and name in prof_reports[category]:
        del prof_reports[category][name]
        save_profile_reports(prof_reports, profile)
        removed = True

    custom_reports = load_categorized_custom_reports(path)
    if category in custom_reports and name in custom_reports[category]:
        del custom_reports[category][name]
        _save_categorized_custom_reports(custom_reports, path)
        removed = True

    return removed


def get_all_reports(
    path: Path = CUSTOM_REPORTS_PATH,
    profile: Optional[str] = None,
) -> Dict[str, Dict[str, str]]:
    """Return profile reports merged with all categorized user-saved reports."""
    merged: Dict[str, Dict[str, str]] = {
        cat: dict(items) for cat, items in load_profile_reports(profile).items()
    }
    for cat, items in load_categorized_custom_reports(path).items():
        merged.setdefault(cat, {}).update(items)
    return merged


def get_few_shot_examples(
    question: str,
    k: int = 3,
    path: Path = CUSTOM_REPORTS_PATH,
    profile: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """Return up to k most relevant (question, sql) golden examples for few-shot prompting."""
    q_tokens = _tokenize(question)
    scored: List[Tuple[int, str, str]] = []

    for items in get_all_reports(path=path, profile=profile).values():
        for ex_q, ex_sql in items.items():
            overlap = len(q_tokens & _tokenize(ex_q))
            if overlap > 0:
                scored.append((overlap, ex_q, ex_sql))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [(ex_q, ex_sql) for _, ex_q, ex_sql in scored[:k]]
