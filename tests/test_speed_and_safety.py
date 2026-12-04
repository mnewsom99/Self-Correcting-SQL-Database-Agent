import pytest

import src.nodes as nodes
from src.graph import build_graph
from src.guardrails import SQLValidationError, validate_and_normalize_sql
from src.query_cache import get_cached_query, save_cached_query


def test_query_cache_roundtrip(tmp_path):
    cache_path = tmp_path / "cache.json"
    save_cached_query(
        "What are the top 5 clients?",
        "SELECT * FROM crm.clients LIMIT 5",
        reasoning="Simple top 5",
        selected_tables=["crm.clients"],
        path=cache_path,
    )
    hit = get_cached_query("what are the top 5 clients", path=cache_path)
    assert hit is not None
    assert "crm.clients" in hit["sql"]


def test_ast_fanout_blocks_multi_fact_join_but_allows_ctes():
    allowed = ["org.departments", "hr.employees", "payroll.paystubs", "sales.orders"]
    bad_sql = (
        "SELECT d.department_name, SUM(ps.gross_pay), SUM(o.total_amount) "
        "FROM org.departments d "
        "JOIN hr.employees e ON d.department_id = e.department_id "
        "JOIN payroll.paystubs ps ON e.employee_id = ps.employee_id "
        "JOIN sales.orders o ON e.employee_id = o.sales_rep_id "
        "GROUP BY d.department_name"
    )
    with pytest.raises(SQLValidationError, match="Cartesian fan-out"):
        validate_and_normalize_sql(bad_sql, allowed_tables=allowed)

    good_sql = (
        "WITH p AS (SELECT e.department_id, SUM(ps.gross_pay) AS pay "
        "FROM payroll.paystubs ps JOIN hr.employees e ON ps.employee_id = e.employee_id GROUP BY e.department_id), "
        "s AS (SELECT e.department_id, SUM(o.total_amount) AS rev "
        "FROM sales.orders o JOIN hr.employees e ON o.sales_rep_id = e.employee_id GROUP BY e.department_id) "
        "SELECT d.department_name, p.pay, s.rev FROM org.departments d "
        "LEFT JOIN p ON d.department_id = p.department_id "
        "LEFT JOIN s ON d.department_id = s.department_id"
    )
    normalized = validate_and_normalize_sql(good_sql, allowed_tables=allowed)
    assert "LIMIT 500" in normalized


def test_multidialect_oracle_and_mssql():
    oracle_sql = validate_and_normalize_sql(
        "SELECT PERSON_ID FROM micase.PERSON",
        allowed_tables=["micase.PERSON"],
        dialect="oracle",
    )
    assert "PERSON" in oracle_sql

    mssql_sql = validate_and_normalize_sql(
        "SELECT TOP 10 client_id FROM crm.clients",
        allowed_tables=["crm.clients"],
        dialect="mssql",
        default_limit=0,
    )
    assert "TOP 10" in mssql_sql


def test_clarify_intent_asks_follow_up():
    app = build_graph()
    result = app.invoke({"question": "top performers", "attempts": 0})
    assert result["intent"] == "clarify"
    assert "clarify" in result["answer"].lower()


def test_fast_mode_skips_llm_narration(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "get_cached_query",
        lambda q: {"sql": "SELECT COUNT(*) AS cnt FROM hr.employees", "reasoning": "cached", "selected_tables": ["hr.employees"]},
    )
    monkeypatch.setattr(nodes, "get_table_names", lambda: ["hr.employees"])
    monkeypatch.setattr(nodes, "explain_query", lambda q, **kw: {"status": "valid", "total_cost": 1.0})
    monkeypatch.setattr(nodes, "get_table_row_counts", lambda: {"hr.employees": 250})
    monkeypatch.setattr(
        nodes,
        "execute_query",
        lambda q, **kw: {"status": "success", "columns": ["cnt"], "rows": [{"cnt": 250}], "rowcount": 1, "latency_ms": 2},
    )
    monkeypatch.setattr(nodes, "save_cached_query", lambda *a, **kw: None)
    monkeypatch.setattr(
        nodes,
        "get_llm_router",
        lambda: (_ for _ in ()).throw(AssertionError("LLM should not be called on cache hit + fast_mode")),
    )

    app = build_graph()
    result = app.invoke({"question": "How many employees?", "attempts": 0, "fast_mode": True})
    assert result["cache_hit"] is True
    assert "250" in result["answer"]
