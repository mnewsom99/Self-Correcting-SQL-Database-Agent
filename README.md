# Self-Correcting SQL Database Agent

A **local-first**, privacy-preserving, self-correcting SQL Database Agent built with **LangGraph**, **Ollama (default: `qwen2.5-coder:14b`)**, **Gemini API (Zero-Data Cloud Escalation)**, **`sqlglot` AST guardrails**, **multi-schema PostgreSQL** (plus `oracle`/`mssql` dialect support), and **Streamlit**.

## Key Features

- **Zero-Data Cloud Escalation (`src/privacy.py`, `src/llm_router.py`, `src/nodes.py`):**
  - Runs locally on **Ollama (`qwen2.5-coder:14b` with `keep_alive=30m` and `180s` timeout)** by default.
  - Escalates to **Gemini** (via `x-goog-api-key` header with dynamic model discovery and automatic `404`/`429`/`503` fallback) after local retries (`LOCAL_MAX_ATTEMPTS`), repeated failing SQL, or Ollama unavailability.
  - **Query result rows never leave your machine** (`ALLOW_CLOUD_DATA_SYNTHESIS=false` by default): Gemini only sees sanitized DDL (no live `[values: ...]` samples), sanitized errors, and question/SQL structure; `format_answer` synthesizes results locally via Ollama or deterministic local stats.
- **Self-Learning 5-Column Database Knowledge (`src/knowledge.py`, `profiles/enterprise_erp/database_knowledge.json`):**
  - Uses a 5-column semantic layer (`Category`, `Identifier / Table Name`, `Column(s) / Logic Rule`, `Description / Purpose`, `Notes`).
  - Automatically learns new rules from self-corrections and Gemini escalations, supports **`Learn from Conversation`** review, manual rule teaching, and `.xlsx`/`.csv` import/export.
- **Speed & Accuracy Guardrails (`src/guardrails.py`, `src/db.py`, `src/query_cache.py`):**
  - **AST Fan-Out & Cardinality Sanity Check:** Detects multi-fact-table Cartesian fan-out in flat `SELECT`s and inflated counts against `pg_stat_user_tables`.
  - **FK-Aware Schema Pruning:** Narrows 44+ tables down to the top relevant tables + 1-hop foreign-key neighbors.
  - **Query Cache & Fast Mode:** Exact/normalized question-to-SQL cache (`⚡ Query Cache Hit`) and optional Fast Mode to skip final LLM narration.
  - **Multi-Dialect Support (`DB_DIALECT=postgres|oracle|mssql`):** `sqlglot` AST validation (read-only, single statement, `schema.table` allowlist, `LIMIT 500`), PostgreSQL `EXPLAIN (FORMAT JSON)`, `SET TRANSACTION READ ONLY`, and `statement_timeout`.
- **44-Table Enterprise ERP Sample Database (`docker-compose.yml`, `scripts/schema_erp.sql`, `scripts/seed_db.py`):**
  - 6 schemas (`org`, `hr`, `payroll`, `crm`, `inventory`, `sales`) with 44 tables and 42,000+ seeded rows.
- **Streamlit Workbench (`app.py`, `src/reports.py`, `src/export.py`):**
  - Interactive Plotly Bar/Line charts, KPI metric cards, single-row Sort + Export toolbar (CSV/Excel/JSON/PDF), and full CRUD for **Saved SQL Reports** & custom **Categories**.

## Getting Started

1. Copy `.env.example` to `.env` and configure your keys/models:
   ```bash
   cp .env.example .env
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start and seed the 44-table Enterprise ERP PostgreSQL database:
   ```bash
   docker compose up -d
   python scripts/seed_db.py
   ```
4. Pull the default local Ollama model (if not already installed):
   ```bash
   ollama pull qwen2.5-coder:14b
   ```
5. Run the Streamlit web app or interactive CLI:
   ```bash
   streamlit run app.py
   # or
   python main.py
   ```

## Testing & Evaluation

Run the full unit test suite (**44 tests** covering guardrails, AST fan-out, multi-dialect, zero-data privacy, 5-column knowledge, query cache, reports, exports, and LangGraph routing):
```bash
pytest -v
```

Run the Golden SQL benchmark against the live database:
```bash
python scripts/eval.py
```
