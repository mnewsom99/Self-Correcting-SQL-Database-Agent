"""Hardened, lazy-initialized multi-schema PostgreSQL layer with FK-aware schema pruning."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import os
import re
import time
from typing import Any, Iterable, Optional
from urllib.parse import urlsplit, urlunsplit

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

load_dotenv()

logger = logging.getLogger(__name__)

_engine: Optional[Engine] = None
_schema_cache: Optional[str] = None
_tables_cache: Optional[list[str]] = None
_table_meta_cache: Optional[dict[str, "TableMetadata"]] = None

# Column name suffixes/keywords likely to hold low-cardinality categorical values
_CATEGORICAL_HINTS = (
    "status", "type", "category", "level", "region", "state", "priority",
    "role", "stage", "mode", "tier", "channel", "method", "division", "industry",
)
_SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}
_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "of", "to", "for",
    "by", "with", "all", "show", "list", "how", "many", "what", "which", "who",
    "have", "has", "their", "from", "me", "please", "can", "you", "get", "find",
    "total", "count", "average", "avg", "sum", "top", "most", "each", "per",
}


@dataclass
class TableMetadata:
    """Introspected metadata for a single PostgreSQL table."""

    schema: str
    table: str
    full_name: str
    comment: str = ""
    columns_text: list[str] = field(default_factory=list)
    column_names: list[str] = field(default_factory=list)
    fk_targets: set[str] = field(default_factory=set)
    ddl_block: str = ""


def mask_database_url(url: Optional[str]) -> str:
    """Return a display-safe DATABASE_URL with password masked."""
    if not url:
        return "Not configured"
    try:
        parts = urlsplit(url)
        if parts.password:
            netloc = f"{parts.username}:****@{parts.hostname}"
            if parts.port:
                netloc += f":{parts.port}"
            return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
        return url
    except Exception:
        return url.split("@")[-1] if "@" in url else url


def get_engine() -> Engine:
    """Lazily initialize and return the SQLAlchemy Engine."""
    global _engine
    if _engine is None:
        database_url = os.getenv("DATABASE_URL")
        if not database_url:
            raise ValueError("DATABASE_URL environment variable is not set.")
        _engine = create_engine(database_url, pool_pre_ping=True)
    return _engine


def reset_engine() -> None:
    """Dispose and clear the cached engine (useful for tests or env reloads)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None


def clear_schema_cache() -> None:
    """Clear cached database schema, table list, and metadata."""
    global _schema_cache, _tables_cache, _table_meta_cache
    _schema_cache = None
    _tables_cache = None
    _table_meta_cache = None


def _get_target_schemas(inspector: Any) -> list[str]:
    """Return configured DB_SCHEMAS or all non-system PostgreSQL schemas."""
    env_schemas = (os.getenv("DB_SCHEMAS") or "").strip()
    available = [s for s in inspector.get_schema_names() if s not in _SYSTEM_SCHEMAS and not s.startswith("pg_temp")]
    if env_schemas:
        requested = [s.strip() for s in env_schemas.split(",") if s.strip()]
        matched = [s for s in requested if s in available]
        if matched:
            return matched
    return available or ["public"]


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _get_sample_values(
    engine: Engine,
    schema_name: str,
    table_name: str,
    col_name: str,
    max_values: int = 8,
) -> list[str]:
    """Fetch up to max_values distinct non-null values for a low-cardinality column."""
    safe_table = f"{_quote_ident(schema_name)}.{_quote_ident(table_name)}"
    safe_col = _quote_ident(col_name)
    sql = text(
        f"SELECT DISTINCT {safe_col} FROM {safe_table} "
        f"WHERE {safe_col} IS NOT NULL LIMIT :lim"
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '2000'"))
            rows = conn.execute(sql, {"lim": max_values + 1}).fetchall()
            if 0 < len(rows) <= max_values:
                return [str(r[0]) for r in rows]
    except Exception:
        return []
    return []


def _introspect_all(force_refresh: bool = False, include_samples: bool = True) -> dict[str, TableMetadata]:
    """Introspect all configured schemas and cache TableMetadata keyed by schema.table."""
    global _schema_cache, _tables_cache, _table_meta_cache
    if _table_meta_cache is not None and not force_refresh:
        return _table_meta_cache

    engine = get_engine()
    inspector = inspect(engine)
    schemas = _get_target_schemas(inspector)

    meta_map: dict[str, TableMetadata] = {}
    all_tables: list[str] = []

    for schema_name in schemas:
        table_names = list(inspector.get_table_names(schema=schema_name))
        for table_name in table_names:
            full_name = f"{schema_name}.{table_name}" if schema_name != "public" or len(schemas) > 1 else table_name
            pk_constraint = inspector.get_pk_constraint(table_name, schema=schema_name) or {}
            pk_cols = set(pk_constraint.get("constrained_columns") or [])

            table_comment = ""
            try:
                comment_dict = inspector.get_table_comment(table_name, schema=schema_name) or {}
                table_comment = (comment_dict.get("text") or "").strip()
            except Exception:
                table_comment = ""

            columns_info: list[str] = []
            col_names: list[str] = []
            columns = inspector.get_columns(table_name, schema=schema_name)
            for col in columns:
                col_name = col["name"]
                col_names.append(col_name)
                col_type = str(col["type"])
                nullable = "NULL" if col.get("nullable", True) else "NOT NULL"
                pk_tag = " PRIMARY KEY" if col_name in pk_cols else ""
                col_comment = (col.get("comment") or "").strip()
                comment_tag = f" -- {col_comment}" if col_comment else ""

                sample_tag = ""
                if include_samples and any(h in col_name.lower() for h in _CATEGORICAL_HINTS):
                    if any(t in col_type.upper() for t in ("CHAR", "TEXT", "VARCHAR", "ENUM")):
                        samples = _get_sample_values(engine, schema_name, table_name, col_name)
                        if samples:
                            formatted = ", ".join(repr(s) for s in samples)
                            sample_tag = f" [values: {formatted}]"

                columns_info.append(
                    f"  - {col_name} ({col_type}) {nullable}{pk_tag}{sample_tag}{comment_tag}"
                )

            fkeys = inspector.get_foreign_keys(table_name, schema=schema_name)
            fk_info: list[str] = []
            fk_targets: set[str] = set()
            for fk in fkeys:
                ref_schema = fk.get("referred_schema") or schema_name
                ref_table = fk["referred_table"]
                ref_full = f"{ref_schema}.{ref_table}" if ref_schema != "public" or len(schemas) > 1 else ref_table
                fk_targets.add(ref_full)
                referred_cols = fk["referred_columns"]
                constrained_cols = fk["constrained_columns"]
                fk_info.append(
                    f"  - FOREIGN KEY ({', '.join(constrained_cols)}) "
                    f"REFERENCES {ref_full}({', '.join(referred_cols)})"
                )

            header = f"Table: {full_name}"
            if table_comment:
                header += f" -- {table_comment}"
            ddl_block = f"{header}\nColumns:\n" + "\n".join(columns_info)
            if fk_info:
                ddl_block += "\nForeign Keys:\n" + "\n".join(fk_info)

            meta_map[full_name] = TableMetadata(
                schema=schema_name,
                table=table_name,
                full_name=full_name,
                comment=table_comment,
                columns_text=columns_info,
                column_names=col_names,
                fk_targets=fk_targets,
                ddl_block=ddl_block,
            )
            all_tables.append(full_name)

    _table_meta_cache = meta_map
    _tables_cache = all_tables
    _schema_cache = "\n\n".join(m.ddl_block for m in meta_map.values())
    return meta_map


def get_table_names(force_refresh: bool = False) -> list[str]:
    """Return cached list of qualified table names in the connected database."""
    if _tables_cache is not None and not force_refresh:
        return list(_tables_cache)
    _introspect_all(force_refresh=force_refresh)
    return list(_tables_cache or [])


def get_schema_summary(force_refresh: bool = False) -> dict[str, list[str]]:
    """Return {schema_name: [table_names]} for UI exploration and schema Q&A."""
    meta_map = _introspect_all(force_refresh=force_refresh)
    grouped: dict[str, list[str]] = {}
    for m in meta_map.values():
        grouped.setdefault(m.schema, []).append(m.full_name)
    return grouped


def get_db_schema(
    force_refresh: bool = False,
    include_samples: bool = True,
    selected_tables: Optional[Iterable[str]] = None,
) -> str:
    """
    Dynamically retrieve and cache the database schema.
    If selected_tables is provided, return only those tables' DDL blocks.
    """
    meta_map = _introspect_all(force_refresh=force_refresh, include_samples=include_samples)
    if selected_tables is None:
        return _schema_cache or ""
    selected_set = {t.lower() for t in selected_tables}
    blocks = [m.ddl_block for k, m in meta_map.items() if k.lower() in selected_set]
    return "\n\n".join(blocks) if blocks else (_schema_cache or "")


def select_relevant_tables(question: str, max_tables: int = 12) -> list[str]:
    """
    FK-aware schema pruning: score tables against the question and expand 1-hop FK
    neighbors so multi-table joins remain intact while keeping prompts compact.
    """
    meta_map = _introspect_all()
    if len(meta_map) <= max_tables:
        return list(meta_map.keys())

    q_tokens = set(re.findall(r"[a-z0-9_]+", (question or "").lower())) - _STOPWORDS
    # Expand common business synonyms
    synonyms = {
        "customer": {"client", "clients", "crm"},
        "customers": {"client", "clients", "crm"},
        "client": {"clients", "crm", "contracts", "invoices"},
        "staff": {"employee", "employees", "hr"},
        "salary": {"salaries", "compensation", "paystubs", "payroll"},
        "pay": {"payroll", "paystubs", "payments", "compensation"},
        "payroll": {"paystubs", "payroll_runs", "employee_compensation", "hr"},
        "stock": {"warehouse_stock", "stock_movements", "inventory", "products"},
        "inventory": {"warehouse_stock", "products", "warehouses", "purchase_orders"},
        "revenue": {"orders", "order_items", "invoices", "payments", "sales"},
        "sales": {"orders", "order_items", "invoices", "opportunities", "clients"},
        "department": {"departments", "org", "employees"},
        "margin": {"order_items", "products", "orders"},
        "overdue": {"invoices", "payments", "support_tickets"},
    }
    expanded_tokens = set(q_tokens)
    for tok in q_tokens:
        expanded_tokens.update(synonyms.get(tok, set()))

    scored: list[tuple[int, str]] = []
    for full_name, m in meta_map.items():
        score = 0
        tbl_tokens = set(re.findall(r"[a-z0-9_]+", f"{m.schema} {m.table} {m.comment}".lower()))
        col_tokens = set(re.findall(r"[a-z0-9_]+", " ".join(m.column_names).lower()))
        score += 4 * len(expanded_tokens & tbl_tokens)
        score += 1 * len(expanded_tokens & col_tokens)
        if score > 0:
            scored.append((score, full_name))

    scored.sort(key=lambda item: item[0], reverse=True)
    seed_tables = [name for _, name in scored[: max(4, max_tables // 2)]]

    if not seed_tables:
        return list(meta_map.keys())[:max_tables]

    # Expand 1-hop FK neighbors (both outgoing and incoming)
    selected = list(seed_tables)
    selected_set = set(selected)
    for tbl in list(seed_tables):
        meta = meta_map.get(tbl)
        if not meta:
            continue
        for target in meta.fk_targets:
            if target not in selected_set and len(selected) < max_tables:
                selected.append(target)
                selected_set.add(target)
        # Incoming FKs from other tables
        for other_name, other_meta in meta_map.items():
            if tbl in other_meta.fk_targets and other_name not in selected_set and len(selected) < max_tables:
                selected.append(other_name)
                selected_set.add(other_name)

    return selected


_row_counts_cache: Optional[dict[str, int]] = None


def get_table_row_counts(force_refresh: bool = False) -> dict[str, int]:
    """Return approximate live row counts keyed by schema.table and table name (PostgreSQL)."""
    global _row_counts_cache
    if _row_counts_cache is not None and not force_refresh:
        return dict(_row_counts_cache)

    dialect = (os.getenv("DB_DIALECT", "postgres") or "postgres").strip().lower()
    if dialect not in ("postgres", "postgresql"):
        return {}

    counts: dict[str, int] = {}
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            rows = conn.execute(
                text("SELECT schemaname, relname, n_live_tup FROM pg_stat_user_tables")
            ).fetchall()
            for schema_name, relname, n_live in rows:
                val = int(n_live or 0)
                counts[f"{schema_name}.{relname}".lower()] = val
                counts[str(relname).lower()] = max(counts.get(str(relname).lower(), 0), val)
        _row_counts_cache = counts
    except Exception:
        return {}
    return dict(_row_counts_cache)


def explain_query(
    query: str,
    timeout_ms: Optional[int] = None,
    dialect: Optional[str] = None,
) -> dict[str, Any]:
    """
    Dry-run a SQL query using PostgreSQL EXPLAIN (FORMAT JSON) in a read-only transaction.
    For non-PostgreSQL dialects (oracle, mssql), skips PG-specific EXPLAIN.
    """
    active_dialect = (dialect or os.getenv("DB_DIALECT", "postgres") or "postgres").strip().lower()
    if active_dialect not in ("postgres", "postgresql"):
        return {"status": "skipped", "total_cost": 0.0}

    timeout_val = int(timeout_ms or os.getenv("SQL_STATEMENT_TIMEOUT_MS", "10000"))
    engine = get_engine()
    with engine.connect() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        connection.execute(text(f"SET LOCAL statement_timeout = '{timeout_val}'"))
        result = connection.execute(text(f"EXPLAIN (FORMAT JSON) {query}"))
        plan_raw = result.scalar()
        total_cost = 0.0
        if isinstance(plan_raw, list) and plan_raw:
            total_cost = float((plan_raw[0].get("Plan") or {}).get("Total Cost", 0.0))
        return {"status": "valid", "total_cost": total_cost}


def execute_query(
    query: str,
    timeout_ms: Optional[int] = None,
    dialect: Optional[str] = None,
) -> dict[str, Any]:
    """
    Execute a validated read-only SQL query with a statement timeout. Never commits write operations.
    """
    active_dialect = (dialect or os.getenv("DB_DIALECT", "postgres") or "postgres").strip().lower()
    timeout_val = int(timeout_ms or os.getenv("SQL_STATEMENT_TIMEOUT_MS", "10000"))
    engine = get_engine()
    start = time.perf_counter()

    with engine.connect() as connection:
        if active_dialect in ("postgres", "postgresql"):
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text(f"SET LOCAL statement_timeout = '{timeout_val}'"))
        elif active_dialect == "oracle":
            connection.execute(text("SET TRANSACTION READ ONLY"))
        result = connection.execute(text(query))
        latency_ms = int((time.perf_counter() - start) * 1000)

        if result.returns_rows:
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
            return {
                "status": "success",
                "columns": columns,
                "rows": rows,
                "rowcount": len(rows),
                "latency_ms": latency_ms,
            }

        return {
            "status": "success",
            "columns": [],
            "rows": [],
            "rowcount": result.rowcount,
            "latency_ms": latency_ms,
        }
