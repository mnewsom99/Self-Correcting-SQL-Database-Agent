import pytest

from src.guardrails import (
    SQLValidationError,
    normalize_sql_fingerprint,
    validate_and_normalize_sql,
)


def test_allows_simple_select_and_injects_limit():
    sql = validate_and_normalize_sql(
        "SELECT * FROM offenders WHERE supervision_status = 'Active'",
        allowed_tables=["offenders"],
        default_limit=250,
    )
    assert "LIMIT 250" in sql.upper()
    assert "SELECT" in sql.upper()


def test_preserves_existing_limit():
    sql = validate_and_normalize_sql(
        "SELECT offender_id FROM offenders LIMIT 5",
        allowed_tables=["offenders"],
        default_limit=500,
    )
    assert "LIMIT 5" in sql.upper()
    assert "LIMIT 500" not in sql.upper()


def test_allows_read_only_cte():
    query = """
    WITH active AS (
        SELECT offender_id FROM offenders WHERE supervision_status = 'Active'
    )
    SELECT COUNT(*) FROM active
    """
    sql = validate_and_normalize_sql(query, allowed_tables=["offenders"])
    assert "WITH active AS" in sql


@pytest.mark.parametrize(
    "bad_sql",
    [
        "DROP TABLE offenders",
        "DELETE FROM offenders WHERE offender_id = 1",
        "UPDATE offenders SET supervision_status = 'Closed'",
        "INSERT INTO offenders (first_name) VALUES ('Evil')",
        "ALTER TABLE offenders ADD COLUMN x INT",
        "TRUNCATE TABLE offenders",
        "SELECT * FROM offenders; DROP TABLE offenders;",
        "WITH d AS (DELETE FROM offenders RETURNING *) SELECT * FROM d",
        "SELECT pg_sleep(10)",
        "SELECT * FROM offenders INTO new_table",
    ],
)
def test_blocks_destructive_or_unsafe_sql(bad_sql):
    with pytest.raises(SQLValidationError):
        validate_and_normalize_sql(bad_sql, allowed_tables=["offenders"])


def test_blocks_unlisted_table():
    with pytest.raises(SQLValidationError, match="secret_payroll"):
        validate_and_normalize_sql(
            "SELECT * FROM secret_payroll",
            allowed_tables=["offenders", "officers"],
        )


def test_strips_markdown_fences():
    sql = validate_and_normalize_sql(
        "```sql\nSELECT COUNT(*) FROM offenders;\n```",
        allowed_tables=["offenders"],
    )
    assert sql.upper().startswith("SELECT")


def test_normalize_fingerprint():
    a = normalize_sql_fingerprint("  SELECT  *  FROM offenders; ")
    b = normalize_sql_fingerprint("select * from offenders")
    assert a == b
