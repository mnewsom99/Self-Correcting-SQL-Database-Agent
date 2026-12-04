"""Deterministic SQL AST guardrails using sqlglot (PostgreSQL dialect)."""

from __future__ import annotations

import os
import re
from typing import Iterable, Optional

import sqlglot
from sqlglot import exp


class SQLValidationError(ValueError):
    """Raised when a generated SQL query violates syntax or read-only guardrails."""


# Expression types strictly forbidden anywhere in the AST (including inside CTEs/subqueries)
_FORBIDDEN_EXPRESSIONS = tuple(
    cls
    for cls in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "Command", None),
        getattr(exp, "Copy", None),
        getattr(exp, "Grant", None),
        getattr(exp, "Revoke", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Merge", None),
        getattr(exp, "Set", None),
        getattr(exp, "Transaction", None),
        getattr(exp, "Commit", None),
        getattr(exp, "Rollback", None),
        getattr(exp, "Into", None),  # SELECT ... INTO new_table
    )
    if cls is not None
)

_ALLOWED_ROOT_EXPRESSIONS = tuple(
    cls
    for cls in (
        getattr(exp, "Select", None),
        getattr(exp, "Union", None),
        getattr(exp, "Intersect", None),
        getattr(exp, "Except", None),
        getattr(exp, "Subquery", None),
    )
    if cls is not None
)

_FORBIDDEN_FUNCTIONS = {
    "pg_sleep",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "pg_stat_file",
    "lo_import",
    "lo_export",
    "dblink",
    "dblink_exec",
    "dblink_connect",
}


_FACT_TABLE_NAMES = {
    "paystubs", "orders", "order_items", "invoices", "payments",
    "timesheets", "support_tickets", "stock_movements", "returns",
    "purchase_orders", "purchase_order_items", "shipments",
}

_DIALECT_MAP = {
    "postgres": "postgres",
    "postgresql": "postgres",
    "oracle": "oracle",
    "mssql": "tsql",
    "tsql": "tsql",
    "sqlserver": "tsql",
}


def get_sqlglot_dialect(dialect: Optional[str] = None) -> str:
    """Return the normalized sqlglot dialect name from arg or DB_DIALECT env var."""
    raw = (dialect or os.getenv("DB_DIALECT", "postgres") or "postgres").strip().lower()
    return _DIALECT_MAP.get(raw, "postgres")


def check_cartesian_fanout(tree: exp.Expression) -> None:
    """
    Detect potential Cartesian fan-out when a single SELECT block directly joins
    two or more physical fact tables alongside SUM/COUNT aggregations.
    """
    cte_names = {
        cte.alias_or_name.lower()
        for cte in tree.find_all(exp.CTE)
        if cte.alias_or_name
    }
    for select_node in tree.find_all(exp.Select):
        # Inspect only tables directly in this SELECT's FROM / JOINs (not nested subqueries)
        joins = select_node.args.get("joins") or []
        if not joins:
            continue
        direct_fact_tables: set[str] = set()
        from_expr = select_node.args.get("from") or select_node.args.get("from_")
        if from_expr and isinstance(from_expr.this, exp.Table):
            tname = (from_expr.this.name or "").lower()
            if tname and tname not in cte_names and tname in _FACT_TABLE_NAMES:
                direct_fact_tables.add(tname)
        for j in joins:
            if isinstance(j.this, exp.Table):
                tname = (j.this.name or "").lower()
                if tname and tname not in cte_names and tname in _FACT_TABLE_NAMES:
                    direct_fact_tables.add(tname)

        if len(direct_fact_tables) >= 2:
            # Check if this SELECT has SUM or COUNT aggregations
            has_agg = any(
                isinstance(fn, (exp.Sum, exp.Count))
                for fn in select_node.find_all(exp.Sum, exp.Count)
            )
            # Ignore parent-child header->detail joins like orders + order_items
            if has_agg and direct_fact_tables != {"orders", "order_items"} and direct_fact_tables != {"purchase_orders", "purchase_order_items"}:
                joined_list = ", ".join(sorted(direct_fact_tables))
                raise SQLValidationError(
                    f"Potential Cartesian fan-out detected: joining multiple fact tables ({joined_list}) "
                    "with aggregations in one SELECT. Pre-aggregate each fact table in its own separate CTE first."
                )


def strip_markdown_fences(raw_sql: str) -> str:
    """Strip markdown code fences and surrounding whitespace from SQL text."""
    cleaned = (raw_sql or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
    return cleaned.strip()


def normalize_sql_fingerprint(sql: str) -> str:
    """Produce a canonical lowercase fingerprint to detect repeated identical queries."""
    cleaned = strip_markdown_fences(sql).rstrip(";").strip()
    return re.sub(r"\s+", " ", cleaned).lower()


def validate_and_normalize_sql(
    raw_sql: str,
    allowed_tables: Optional[Iterable[str]] = None,
    default_limit: Optional[int] = None,
    dialect: Optional[str] = None,
    check_fanout: bool = True,
) -> str:
    """
    Validate a SQL query via sqlglot AST and enforce read-only + LIMIT guardrails.

    Returns the normalized SQL string if valid, or raises SQLValidationError.
    """
    cleaned = strip_markdown_fences(raw_sql)
    if not cleaned:
        raise SQLValidationError("Empty SQL query generated.")

    sg_dialect = get_sqlglot_dialect(dialect)
    if default_limit is None:
        default_limit = int(os.getenv("SQL_DEFAULT_LIMIT", "500"))

    try:
        parsed = sqlglot.parse(cleaned, read=sg_dialect)
    except Exception as exc:
        raise SQLValidationError(f"SQL syntax error: {exc}") from exc

    statements = [stmt for stmt in parsed if stmt is not None]
    if len(statements) == 0:
        raise SQLValidationError("No executable SQL statement found.")
    if len(statements) > 1:
        raise SQLValidationError(
            "Multiple SQL statements detected. Only a single read-only SELECT query is allowed."
        )

    tree = statements[0]

    # 1. Verify root expression is a read-only query
    if not isinstance(tree, _ALLOWED_ROOT_EXPRESSIONS):
        raise SQLValidationError(
            f"Forbidden SQL statement type '{type(tree).__name__}'. Only read-only SELECT queries are permitted."
        )

    # 2. Walk entire AST for forbidden DML/DDL/admin nodes (catches writable CTEs & SELECT INTO)
    for forbidden_cls in _FORBIDDEN_EXPRESSIONS:
        if tree.find(forbidden_cls) is not None:
            raise SQLValidationError(
                f"Forbidden SQL operation '{forbidden_cls.__name__}' detected inside query."
            )

    # 3. Block dangerous PostgreSQL system/DoS functions
    for func in tree.find_all(exp.Anonymous, exp.Func):
        func_name = (func.name or "").lower()
        if not func_name and hasattr(func, "sql_name"):
            func_name = str(func.sql_name()).lower()
        if func_name in _FORBIDDEN_FUNCTIONS:
            raise SQLValidationError(
                f"Forbidden PostgreSQL function '{func_name}' is not allowed."
            )

    # 4. Validate table allowlist (excluding CTE names defined within this query)
    if allowed_tables is not None:
        allowed_full = {t.lower() for t in allowed_tables}
        # Map unqualified table names -> list of qualified names for ambiguity detection
        short_to_full: dict[str, list[str]] = {}
        for full_t in allowed_full:
            short = full_t.split(".")[-1]
            short_to_full.setdefault(short, []).append(full_t)

        cte_names = {
            cte.alias_or_name.lower()
            for cte in tree.find_all(exp.CTE)
            if cte.alias_or_name
        }
        blocked_schemas = {"pg_catalog", "information_schema", "pg_toast"}
        for table in tree.find_all(exp.Table):
            tbl_name = (table.name or "").lower()
            tbl_db = (table.db or "").lower()
            if not tbl_name:
                continue
            if not tbl_db and tbl_name in cte_names:
                continue
            if tbl_db in blocked_schemas:
                raise SQLValidationError(
                    f"Access to system schema '{tbl_db}' is not permitted."
                )

            qualified = f"{tbl_db}.{tbl_name}" if tbl_db else tbl_name
            if tbl_db:
                if qualified not in allowed_full:
                    raise SQLValidationError(
                        f"Table '{qualified}' does not exist or is not permitted. "
                        f"Use one of the schema-qualified tables: {', '.join(sorted(allowed_full)[:15])}"
                    )
            else:
                if tbl_name in allowed_full:
                    continue
                matches = short_to_full.get(tbl_name, [])
                if len(matches) == 1:
                    continue
                if len(matches) > 1:
                    raise SQLValidationError(
                        f"Table '{tbl_name}' is ambiguous across schemas ({', '.join(matches)}). "
                        "Please qualify it with its schema name."
                    )
                raise SQLValidationError(
                    f"Table '{table.name}' does not exist or is not permitted. "
                    f"Available tables: {', '.join(sorted(allowed_full)[:15])}"
                )

    # 5. Check for Cartesian fan-out across multiple fact tables
    if check_fanout:
        check_cartesian_fanout(tree)

    # 6. Enforce a default LIMIT if none is specified at the outer level
    if default_limit and default_limit > 0 and tree.args.get("limit") is None:
        if hasattr(tree, "limit"):
            tree = tree.limit(default_limit)

    return tree.sql(dialect=sg_dialect)
