import pytest

from src.guardrails import SQLValidationError, validate_and_normalize_sql
from src.privacy import (
    sanitize_error_for_cloud,
    sanitize_history_for_cloud,
    sanitize_schema_for_cloud,
    summarize_results_deterministically,
)


def test_sanitize_schema_strips_sample_values():
    raw = (
        "Table: hr.employees\n"
        "Columns:\n"
        "  - employment_status (VARCHAR(20)) NOT NULL [values: 'Active', 'Terminated']"
    )
    cleaned = sanitize_schema_for_cloud(raw)
    assert "[values:" not in cleaned
    assert "hr.employees" in cleaned
    assert "employment_status" in cleaned


def test_sanitize_history_strips_summary_and_literals():
    history = [
        {
            "question": "Show active clients",
            "sql": "SELECT * FROM crm.clients WHERE company_name = 'Acme Corp'",
            "summary": "Acme Corp has $500,000 balance.",
        }
    ]
    cleaned = sanitize_history_for_cloud(history)
    assert len(cleaned) == 1
    assert "summary" not in cleaned[0]
    assert "Acme Corp" not in cleaned[0]["sql"]
    assert "<REDACTED>" in cleaned[0]["sql"]


def test_sanitize_error_redacts_pg_detail():
    err = 'duplicate key value\nDETAIL:  Key (email)=(alice@corp.com) already exists.'
    cleaned = sanitize_error_for_cloud(err)
    assert "alice@corp.com" not in cleaned
    assert "DETAIL: <redacted>" in cleaned


def test_deterministic_summary():
    assert "0 rows" in summarize_results_deterministically("q", "SELECT 1", [])
    assert "42" in summarize_results_deterministically("q", "SELECT 42 AS cnt", [{"cnt": 42}])
    multi = [{"a": 1, "b": 2}, {"a": 3, "b": 4}]
    assert "2 rows" in summarize_results_deterministically("q", "SELECT a, b", multi)


def test_multischema_guardrails_allow_qualified_and_block_system():
    allowed = ["hr.employees", "payroll.paystubs", "crm.clients", "sales.orders"]
    sql = "SELECT e.first_name, p.net_pay FROM hr.employees e JOIN payroll.paystubs p ON e.employee_id = p.employee_id"
    normalized = validate_and_normalize_sql(sql, allowed_tables=allowed)
    assert "LIMIT 500" in normalized

    with pytest.raises(SQLValidationError):
        validate_and_normalize_sql("SELECT * FROM pg_catalog.pg_tables", allowed_tables=allowed)

    with pytest.raises(SQLValidationError):
        validate_and_normalize_sql("SELECT * FROM payroll.secret_table", allowed_tables=allowed)


def test_multischema_guardrails_detect_ambiguous_short_name():
    allowed = ["crm.addresses", "hr.addresses"]
    with pytest.raises(SQLValidationError, match="ambiguous"):
        validate_and_normalize_sql("SELECT * FROM addresses", allowed_tables=allowed)
