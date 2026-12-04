from src.knowledge import (
    KNOWLEDGE_COLUMNS,
    add_knowledge_entry,
    export_knowledge_csv_bytes,
    export_knowledge_excel_bytes,
    import_knowledge_file,
    learn_from_correction,
    load_knowledge,
    retrieve_relevant_knowledge,
)


def test_knowledge_add_dedup_and_retrieve(tmp_path):
    kb_path = tmp_path / "db_knowledge.json"
    assert add_knowledge_entry(
        "Core Tables & Data Layer",
        "sales.orders",
        "sales_rep_id -> hr.employees.employee_id",
        "Links order to sales rep",
        "CRITICAL: Use sales_rep_id",
        path=kb_path,
    )
    # Duplicate should return False
    assert not add_knowledge_entry(
        "Core Tables & Data Layer",
        "sales.orders",
        "sales_rep_id -> hr.employees.employee_id",
        "Links order to sales rep",
        path=kb_path,
    )

    entries = load_knowledge(kb_path)
    assert len(entries) == 1
    assert list(entries[0].keys()) == KNOWLEDGE_COLUMNS

    ctx = retrieve_relevant_knowledge("Top sales reps by order revenue", ["sales.orders"], path=kb_path)
    assert "sales_rep_id" in ctx


def test_learn_from_correction_extracts_column_rule(tmp_path):
    kb_path = tmp_path / "db_knowledge.json"
    learned = learn_from_correction(
        question="Compare department sales",
        error_history=["PostgreSQL EXPLAIN Error: column o.salesperson_id does not exist"],
        fixed_sql="SELECT e.department_id FROM sales.orders o JOIN hr.employees e ON o.sales_rep_id = e.employee_id",
        reasoning="Use o.sales_rep_id instead of o.salesperson_id",
        path=kb_path,
    )
    assert learned is not None
    assert learned["Category"] == "Learned from Queries"
    assert "o.salesperson_id" in learned["Column(s) / Logic Rule"]
    assert "AUTO-LEARNED" in learned["Notes"]


def test_knowledge_excel_and_csv_roundtrip(tmp_path):
    kb_src = tmp_path / "src.json"
    kb_dst = tmp_path / "dst.json"
    add_knowledge_entry(
        "Business Logic & KPIs",
        "sales.invoices",
        "status = 'Overdue'",
        "Overdue AR invoices",
        "Filter by status",
        path=kb_src,
    )

    xlsx_bytes = export_knowledge_excel_bytes(kb_src)
    csv_bytes = export_knowledge_csv_bytes(kb_src)
    assert len(xlsx_bytes) > 0
    assert b"Identifier / Table Name" in csv_bytes

    added = import_knowledge_file(xlsx_bytes, "knowledge.xlsx", path=kb_dst)
    assert added == 1
    assert len(load_knowledge(kb_dst)) == 1


def test_learn_from_escalation_even_without_errors(tmp_path):
    kb_path = tmp_path / "db_knowledge.json"
    learned = learn_from_correction(
        question="Compare payroll and sales by department",
        error_history=[],
        fixed_sql="WITH p AS (SELECT employee_id FROM payroll.paystubs) SELECT * FROM p JOIN hr.employees e ON p.employee_id = e.employee_id",
        reasoning="Pre-aggregate payroll in a CTE before joining employees",
        escalated=True,
        escalation_reason="ollama_unavailable",
        path=kb_path,
    )
    import src.knowledge as knowledge_mod
    from src.llm_router import LLMResponse

    assert learned is not None
    assert learned["Category"] == "Learned from Escalation"
    assert "Use CTEs + joins" in learned["Column(s) / Logic Rule"]
    assert "ollama_unavailable" in learned["Notes"]


def test_learn_from_conversation_extracts_rules(tmp_path, monkeypatch):
    import src.knowledge as knowledge_mod
    from src.llm_router import LLMResponse

    kb_path = tmp_path / "db_knowledge.json"

    class FakeRouter:
        def invoke(self, messages, **kwargs):
            return LLMResponse(
                content='[{"Category": "Business Logic & KPIs", "Identifier / Table Name": "crm.clients", "Column(s) / Logic Rule": "lifecycle_stage = \'Active\'", "Description / Purpose": "Active clients filter", "Notes": "Verified in chat"}]',
                provider="ollama",
                model="qwen2.5-coder:14b",
            )

    monkeypatch.setattr(knowledge_mod, "check_ollama_health", lambda: (True, ["qwen2.5-coder:14b"]))
    monkeypatch.setattr(knowledge_mod, "get_llm_router", lambda: FakeRouter())

    msgs = [
        {"role": "user", "content": "Show active clients"},
        {"role": "assistant", "content": "Found 204 active clients.", "sql": "SELECT * FROM crm.clients WHERE lifecycle_stage = 'Active'", "rows": [{"client_id": 1}]},
    ]
    added = knowledge_mod.learn_from_conversation(msgs, path=kb_path)
    assert len(added) == 1
    assert added[0]["Identifier / Table Name"] == "crm.clients"
    assert "LEARNED FROM CONVERSATION" in added[0]["Notes"]
