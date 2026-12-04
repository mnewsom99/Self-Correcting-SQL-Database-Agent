import src.nodes as nodes
from src.graph import build_graph
from src.llm_router import LLMResponse


def test_chitchat_skips_database(monkeypatch):
    class FakeRouter:
        def invoke(self, messages, **kwargs):
            return LLMResponse(
                content="Hello! Ask me anything about the Enterprise database.",
                provider="ollama",
                model="qwen3-fast:8b",
            )

    monkeypatch.setattr(nodes, "get_llm_router", lambda: FakeRouter())
    monkeypatch.setattr(
        nodes,
        "get_db_schema",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("DB should not be called on chitchat")),
    )

    app = build_graph()
    result = app.invoke({"question": "Hello!", "attempts": 0})
    assert result["intent"] == "chitchat"
    assert "Enterprise" in result["answer"]
    assert result["active_provider"] == "ollama"


def test_schema_qa_skips_sql_execution(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "get_schema_summary",
        lambda: {"crm": ["crm.clients", "crm.contracts"], "payroll": ["payroll.paystubs"]},
    )
    app = build_graph()
    result = app.invoke({"question": "What tables are in this database?", "attempts": 0})
    assert result["intent"] == "schema_qa"
    assert "crm" in result["answer"]
    assert "payroll" in result["answer"]


def test_self_correction_escalates_with_zero_data_privacy(monkeypatch):
    monkeypatch.setenv("LOCAL_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("MAX_TOTAL_ATTEMPTS", "3")
    monkeypatch.setenv("ALLOW_CLOUD_DATA_SYNTHESIS", "false")

    calls = []

    class FakeRouter:
        def invoke(self, messages, force_cloud=False, escalation_reason=None, routing_mode=None, **kwargs):
            calls.append((force_cloud, escalation_reason, routing_mode, messages[-1]["content"]))
            if not force_cloud and len(calls) == 1:
                # Attempt 1: local Ollama generates an unsafe DROP query
                return LLMResponse(
                    content='{"reasoning": "bad", "sql": "DROP TABLE hr.employees"}',
                    provider="ollama",
                    model="qwen3-fast:8b",
                )
            if force_cloud and len(calls) == 2:
                # Attempt 2: escalated Gemini fixes the query (must NOT see live sample values)
                assert "[values:" not in messages[-1]["content"]
                return LLMResponse(
                    content='{"reasoning": "fixed", "sql": "SELECT COUNT(*) AS cnt FROM hr.employees"}',
                    provider="gemini",
                    model="gemini-2.5-flash",
                    escalated=True,
                    escalation_reason=escalation_reason,
                )
            # Final answer synthesis MUST run locally (force_cloud=False, routing_mode="local_only")
            assert force_cloud is False
            assert routing_mode == "local_only"
            return LLMResponse(
                content="There are 250 employees.",
                provider="ollama",
                model="qwen3-fast:8b",
            )

    monkeypatch.setattr(nodes, "get_llm_router", lambda: FakeRouter())
    monkeypatch.setattr(nodes, "check_ollama_health", lambda: (True, ["qwen3-fast:8b"]))
    monkeypatch.setattr(
        nodes,
        "get_db_schema",
        lambda **kwargs: "Table: hr.employees\nColumns:\n  - employee_id (INT)\n  - employment_status (VARCHAR) [values: 'Active']",
    )
    monkeypatch.setattr(nodes, "get_table_names", lambda: ["hr.employees"])
    monkeypatch.setattr(nodes, "explain_query", lambda q: {"status": "valid", "total_cost": 1.0})
    monkeypatch.setattr(nodes, "get_cached_query", lambda q: None)
    monkeypatch.setattr(nodes, "learn_from_correction", lambda **kwargs: None)
    monkeypatch.setattr(nodes, "save_cached_query", lambda *a, **kw: None)
    monkeypatch.setattr(
        nodes,
        "execute_query",
        lambda q: {"status": "success", "columns": ["cnt"], "rows": [{"cnt": 250}], "rowcount": 1, "latency_ms": 5},
    )

    app = build_graph()
    result = app.invoke({"question": "How many employees are there?", "attempts": 0})
    assert result["escalated"] is True
    assert result["cloud_data_redacted"] is True
    assert result["attempts"] == 2
    assert "250" in result["answer"]
