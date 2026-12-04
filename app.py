import os
import queue
import sys
import threading
import time
import uuid

from dotenv import load_dotenv
import pandas as pd
try:
    import plotly.express as px
except ImportError:  # pragma: no cover - optional fallback for slim containers
    px = None
import streamlit as st

# Load env variables before other imports
load_dotenv(override=True)

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from src.db import clear_schema_cache, execute_query, get_schema_summary, mask_database_url
from src.export import df_to_csv_bytes, df_to_excel_bytes, df_to_json_bytes, df_to_pdf_bytes
from src.graph import graph
from src.knowledge import (
    add_knowledge_entry,
    export_knowledge_csv_bytes,
    export_knowledge_excel_bytes,
    import_knowledge_file,
    knowledge_to_dataframe,
    learn_from_conversation,
    load_knowledge,
)
from src.llm_router import check_ollama_health, has_gemini_api_key, list_gemini_models
from src.privacy import allow_cloud_data_synthesis
from src.reports import (
    delete_report,
    get_active_profile,
    get_all_reports,
    save_custom_report,
    update_report,
)

st.set_page_config(
    page_title="Enterprise SQL Database Agent",
    page_icon="🗄️",
    layout="wide",
)

# Clean modern enterprise theme
st.markdown(
    """
<style>
    .stApp {
        background-color: #f8fafc;
    }
    section[data-testid="stSidebar"] {
        background-color: #f1f5f9;
        border-right: 1px solid #e2e8f0;
    }
    .stMarkdown, .stText, h1, h2, h3, h4, h5, h6, label {
        color: #0f172a !important;
    }
    .stChatMessage {
        background-color: #ffffff;
        border-radius: 10px;
        padding: 1rem;
        box-shadow: 0 1px 3px rgba(0,0,0,0.06);
        margin-bottom: 1rem;
        border: 1px solid #e2e8f0;
    }
    button[data-testid="baseButton-primary"] {
        background-color: #4f46e5 !important;
        color: white !important;
        border: none !important;
        border-radius: 6px !important;
        font-weight: 600 !important;
    }
    button[data-testid="baseButton-primary"]:hover {
        background-color: #4338ca !important;
    }
    h1 {
        font-weight: 800 !important;
        color: #1e293b !important;
    }
    .route-badge {
        display: inline-block;
        padding: 0.22rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-bottom: 0.5rem;
    }
    .route-local {
        background-color: #dcfce7;
        color: #166534;
        border: 1px solid #bbf7d0;
    }
    .route-cloud {
        background-color: #fef3c7;
        color: #92400e;
        border: 1px solid #fde68a;
    }
    .privacy-pill {
        display: inline-block;
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 600;
        background-color: #e0e7ff;
        color: #3730a3;
        border: 1px solid #c7d2fe;
        margin-left: 0.35rem;
    }
    div[data-testid="stBottom"] {
        background-color: #f8fafc !important;
        border-top: 1px solid #e2e8f0;
        padding-top: 0.5rem;
        z-index: 999 !important;
    }
    div[data-testid="stStatusWidget"] pre {
        max-height: 220px;
        overflow-y: auto;
    }
</style>
""",
    unsafe_allow_html=True,
)

active_profile = get_active_profile()
zero_data_cloud = not allow_cloud_data_synthesis()

st.title("🗄️ Enterprise SQL Database Agent")
st.markdown(
    f"Query multi-schema PostgreSQL databases (profile: **`{active_profile}`**) in natural language. "
    "Runs **locally via Ollama by default** with **Zero-Data Cloud Escalation to Gemini** "
    "(schema & SQL only — query results stay local), backed by `sqlglot` AST + `EXPLAIN` guardrails."
)

# Session state initialization
if "messages" not in st.session_state:
    st.session_state.messages = []
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
if "show_kb" not in st.session_state:
    st.session_state.show_kb = False

# Environment & backend checks
db_url = os.getenv("DATABASE_URL")
gemini_ready = has_gemini_api_key()
ollama_online, ollama_models = check_ollama_health()

if not db_url:
    st.error("💾 **DATABASE_URL** is not set in `.env`.")
if not ollama_online and not gemini_ready:
    st.error(
        "🔌 **No AI backend available:** Local Ollama is offline and `GEMINI_API_KEY` is not configured. "
        "Start Ollama (`ollama serve`) or add `GEMINI_API_KEY` to `.env`."
    )

# Sidebar Configuration
with st.sidebar:
    st.header("🧠 AI Routing & Privacy")

    routing_labels = {
        "Auto (Local Ollama → Gemini Fallback)": "auto",
        "Local Ollama Only": "local_only",
        "Cloud Gemini Only": "cloud_only",
    }
    default_mode = os.getenv("LLM_ROUTING_MODE", "auto").strip().lower()
    default_label_idx = (
        list(routing_labels.values()).index(default_mode)
        if default_mode in routing_labels.values()
        else 0
    )
    selected_routing_label = st.selectbox("Routing Mode", list(routing_labels.keys()), index=default_label_idx)
    routing_mode = routing_labels[selected_routing_label]

    default_ollama = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:14b")
    if ollama_online:
        st.success(f"🟢 Ollama Online ({len(ollama_models)} models)")
        if default_ollama not in ollama_models:
            ollama_models = [default_ollama] + ollama_models
        ollama_model = st.selectbox(
            "Local Model (Default)",
            ollama_models,
            index=ollama_models.index(default_ollama),
        )
    else:
        st.warning("🔴 Ollama Offline")
        ollama_model = st.text_input("Local Model", value=default_ollama)

    gemini_options = list_gemini_models()
    default_gemini = os.getenv("GEMINI_FALLBACK_MODEL") or os.getenv("LLM_MODEL") or "gemini-3-flash-preview"
    if default_gemini not in gemini_options:
        gemini_options.insert(0, default_gemini)
    gemini_model = st.selectbox(
        "Cloud Escalation Model",
        gemini_options,
        index=gemini_options.index(default_gemini),
    )

    if zero_data_cloud:
        st.info("🔒 **Zero-Data Cloud Privacy:** Active — Gemini only sees sanitized DDL & SQL, never row data.")
    else:
        st.warning("🔓 Cloud data synthesis enabled (`ALLOW_CLOUD_DATA_SYNTHESIS=true`).")

    fast_mode = st.checkbox(
        "⚡ Fast Mode (Skip Prose Summary)",
        value=False,
        help="Skip the final LLM narration step and show tables, charts, and exports immediately after SQL execution.",
    )

    if gemini_ready:
        st.caption("☁️ Cloud Fallback: **Gemini Ready**")
    else:
        st.caption("☁️ Cloud Fallback: **Disabled** (add `GEMINI_API_KEY` to `.env`)")

    st.divider()
    st.header("⚙️ Database & Schemas")
    st.info(f"**Database:** `{mask_database_url(db_url).split('@')[-1] if db_url else 'Not connected'}`")

    dialect_options = ["postgres", "oracle", "mssql"]
    default_dialect = (os.getenv("DB_DIALECT", "postgres") or "postgres").strip().lower()
    if default_dialect not in dialect_options:
        default_dialect = "postgres"
    db_dialect = st.selectbox("SQL Dialect", dialect_options, index=dialect_options.index(default_dialect))

    if db_url:
        col_a, col_b = st.columns(2)
        inspect_clicked = col_a.button("Inspect Schemas", use_container_width=True)
        refresh_clicked = col_b.button("Refresh Cache", use_container_width=True)
        if refresh_clicked:
            clear_schema_cache()
            st.toast("Schema cache cleared.")
        if inspect_clicked or refresh_clicked:
            try:
                grouped = get_schema_summary(force_refresh=refresh_clicked)
                total_tbls = sum(len(v) for v in grouped.values())
                st.success(f"Loaded {total_tbls} tables across {len(grouped)} schemas")
                for schema_name, tbls in grouped.items():
                    with st.expander(f"🗂️ {schema_name} ({len(tbls)} tables)"):
                        for t in tbls:
                            st.caption(f"• `{t}`")
            except Exception as exc:
                st.error(f"Error reading schema: {exc}")
    else:
        st.warning("No database URL set.")

    st.divider()
    st.header("📊 Saved SQL Reports")
    all_reports = get_all_reports()
    if all_reports:
        category = st.selectbox("Category", list(all_reports.keys()))
        report_options = list(all_reports[category].keys())
        selected_report = st.selectbox("Select Report", report_options)
        run_report_clicked = st.button("Run Saved Report", type="primary", use_container_width=True)
        if selected_report:
            with st.expander("✏️ Edit / Delete Report"):
                cat_choices = list(all_reports.keys()) + ["+ New Category..."]
                edit_cat_sel = st.selectbox(
                    "Category",
                    options=cat_choices,
                    index=cat_choices.index(category) if category in cat_choices else 0,
                    key="edit_saved_cat_sel",
                )
                edit_cat = (
                    st.text_input("New Category Name", placeholder="e.g. Monthly Reports", key="edit_saved_new_cat")
                    if edit_cat_sel == "+ New Category..."
                    else edit_cat_sel
                )
                edit_name = st.text_input("Report Name", value=selected_report, key="edit_saved_name")
                edit_sql = st.text_area(
                    "SQL",
                    value=all_reports[category][selected_report],
                    height=140,
                    key="edit_saved_sql",
                )
                ec1, ec2 = st.columns(2)
                if ec1.button("💾 Save", use_container_width=True, key="save_edited_report"):
                    if (edit_cat or "").strip() and edit_name.strip() and edit_sql.strip():
                        update_report(category, selected_report, edit_cat, edit_name, edit_sql)
                        st.toast(f"Saved '{edit_name.strip()}' under '{edit_cat.strip()}'")
                        st.rerun()
                if ec2.button("🗑️ Delete", use_container_width=True, key="delete_saved_report"):
                    delete_report(category, selected_report)
                    st.toast(f"Deleted '{selected_report}'")
                    st.rerun()
    else:
        category = None
        selected_report = None
        run_report_clicked = False
        st.caption("No saved reports found for this profile.")

    with st.expander("➕ New Report / Category"):
        new_rep_cat_opts = (list(all_reports.keys()) if all_reports else []) + ["Saved by You", "+ New Category..."]
        # Deduplicate while preserving order
        new_rep_cat_opts = list(dict.fromkeys(new_rep_cat_opts))
        new_rep_cat_sel = st.selectbox("Category", options=new_rep_cat_opts, key="new_rep_cat_sel")
        new_rep_cat = (
            st.text_input("New Category Name", placeholder="e.g. Monthly Reports", key="new_rep_cat_txt")
            if new_rep_cat_sel == "+ New Category..."
            else new_rep_cat_sel
        )
        new_rep_name = st.text_input("Report Name", placeholder="e.g. Monthly Payroll Summary", key="new_rep_name")
        new_rep_sql = st.text_area("SQL Query", placeholder="SELECT ...", height=110, key="new_rep_sql")
        if st.button("➕ Create Report", use_container_width=True, key="create_new_report_btn"):
            if (new_rep_cat or "").strip() and new_rep_name.strip() and new_rep_sql.strip():
                save_custom_report(new_rep_name.strip(), new_rep_sql.strip(), category=new_rep_cat.strip())
                st.toast(f"Added '{new_rep_name.strip()}' to '{new_rep_cat.strip()}'")
                st.rerun()

    st.divider()
    st.header("🧠 Database Knowledge")
    _kb_entries = load_knowledge()
    _auto_count = sum(1 for e in _kb_entries if "auto-learned" in (e.get("Notes") or "").lower() or "learned from conversation" in (e.get("Notes") or "").lower())
    st.caption(f"**{len(_kb_entries)}** rules active (**{_auto_count}** auto-learned)")

    kb_btn_label = "📖 Hide Database Knowledge" if st.session_state.show_kb else "📖 Database Knowledge"
    if st.button(kb_btn_label, use_container_width=True):
        st.session_state.show_kb = not st.session_state.show_kb
        st.rerun()

    if st.button(
        "🧠 Learn from Conversation",
        use_container_width=True,
        disabled=not bool(st.session_state.messages),
        help="Review the conversation back-and-forth and extract new 5-column rules into Database Knowledge.",
    ):
        with st.spinner("Reviewing conversation to extract new Database Knowledge..."):
            learned_items = learn_from_conversation(st.session_state.messages)
        if learned_items:
            st.success(f"Learned {len(learned_items)} new rule(s)!")
            for item in learned_items:
                st.caption(f"• `{item['Identifier / Table Name']}`: {item['Column(s) / Logic Rule']}")
        else:
            st.info("No new non-duplicate rules found in this conversation.")

    st.divider()
    if st.button("🗑️ Clear Conversation", use_container_width=True):
        st.session_state.messages = []
        st.session_state.chat_history = []
        st.session_state.thread_id = str(uuid.uuid4())
        st.rerun()


def render_route_badge(meta: dict) -> None:
    """Render a compact pill showing model route, latency, and privacy shield."""
    provider = meta.get("provider")
    model = meta.get("model")
    if not provider:
        return
    escalated = meta.get("escalated", False)
    reason = meta.get("escalation_reason")
    attempts = meta.get("attempts")
    latency_ms = meta.get("latency_ms")
    redacted = meta.get("cloud_data_redacted", False)

    parts = []
    if provider == "cache":
        css_cls = "route-local"
        parts.append("⚡ Query Cache Hit")
    elif provider == "ollama":
        css_cls = "route-local"
        parts.append(f"🖥️ Local Ollama · {model}")
    else:
        css_cls = "route-cloud"
        if escalated:
            reason_txt = f" ({reason})" if reason else ""
            parts.append(f"☁️ Escalated to Gemini · {model}{reason_txt}")
        else:
            parts.append(f"☁️ Cloud Gemini · {model}")

    if attempts:
        parts.append(f"{attempts} attempt{'s' if attempts != 1 else ''}")
    if latency_ms:
        parts.append(f"{latency_ms / 1000:.1f}s")

    badge_text = " · ".join(parts)
    privacy_html = '<span class="privacy-pill">🔒 Data Stayed Local</span>' if (provider == "gemini" and redacted) else ""
    st.markdown(f'<span class="route-badge {css_cls}">{badge_text}</span>{privacy_html}', unsafe_allow_html=True)


def _is_chartable(df: pd.DataFrame) -> tuple[bool, str | None, list[str]]:
    """Determine if a DataFrame is suitable for interactive Plotly charts."""
    if df.empty or len(df) < 2 or len(df) > 50 or len(df.columns) < 2:
        return False, None, []
    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    non_numeric_cols = [c for c in df.columns if c not in numeric_cols]
    if len(numeric_cols) >= 1 and len(non_numeric_cols) >= 1:
        return True, non_numeric_cols[0], numeric_cols[:3]
    return False, None, []


def display_dataframe_with_exports(data, message_index: int, title: str = "SQL Query Report") -> None:
    df = pd.DataFrame(data)

    # Compact single-row Sort + Export toolbar (always visible)
    has_sort = len(df) > 1 and len(df.columns) >= 1
    if has_sort:
        c_sort, c_dir, c_fmt, c_dl = st.columns([2.6, 1.3, 1.2, 1.1])
        with c_sort:
            sort_col = st.selectbox(
                "Sort by",
                options=["Sort: Default"] + list(df.columns),
                key=f"sort_col_{message_index}",
                label_visibility="collapsed",
            )
        with c_dir:
            sort_dir = st.selectbox(
                "Order",
                options=["Desc", "Asc"],
                key=f"sort_dir_{message_index}",
                label_visibility="collapsed",
            )
        if sort_col != "Sort: Default" and sort_col in df.columns:
            df = df.sort_values(
                by=sort_col,
                ascending=(sort_dir == "Asc"),
                na_position="last",
            ).reset_index(drop=True)
    else:
        _, c_fmt, c_dl = st.columns([3.9, 1.2, 1.1])

    with c_fmt:
        export_fmt = st.selectbox(
            "Format",
            options=["CSV", "Excel", "JSON", "PDF"],
            key=f"export_fmt_{message_index}",
            label_visibility="collapsed",
        )
    with c_dl:
        fmt_map = {
            "CSV": (df_to_csv_bytes, f"report_{message_index}.csv", "text/csv"),
            "Excel": (df_to_excel_bytes, f"report_{message_index}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "JSON": (df_to_json_bytes, f"report_{message_index}.json", "application/json"),
            "PDF": (lambda d: df_to_pdf_bytes(d, title=title), f"report_{message_index}.pdf", "application/pdf"),
        }
        builder, fname, mime = fmt_map[export_fmt]
        st.download_button(
            "⬇️ Export",
            data=builder(df),
            file_name=fname,
            mime=mime,
            key=f"dl_{message_index}",
            use_container_width=True,
        )

    # Show KPI metric cards for single-row aggregate results
    if len(df) == 1 and 1 <= len(df.columns) <= 5:
        cols = st.columns(len(df.columns))
        for i, col_name in enumerate(df.columns):
            val = df.iloc[0][col_name]
            cols[i].metric(label=str(col_name).replace("_", " ").title(), value=str(val))

    chartable, label_col, num_cols = _is_chartable(df)

    if chartable and label_col:
        tab_table, tab_bar, tab_line = st.tabs(["📋 Table", "📊 Bar Chart", "📈 Line Chart"])
        with tab_table:
            st.dataframe(df, use_container_width=True)
        with tab_bar:
            if px is not None:
                fig_bar = px.bar(df, x=label_col, y=num_cols, barmode="group", title=title)
                st.plotly_chart(fig_bar, use_container_width=True, key=f"bar_{message_index}")
            else:
                st.bar_chart(df.set_index(label_col)[num_cols])
        with tab_line:
            if px is not None:
                fig_line = px.line(df, x=label_col, y=num_cols, markers=True, title=title)
                st.plotly_chart(fig_line, use_container_width=True, key=f"line_{message_index}")
            else:
                st.line_chart(df.set_index(label_col)[num_cols])
    else:
        st.dataframe(df, use_container_width=True)


def render_assistant_message(message: dict, idx: int) -> None:
    """Render a persisted assistant chat turn including badge, text, SQL, dataframe, and save button."""
    if message.get("meta"):
        render_route_badge(message["meta"])

    if message.get("is_dataframe"):
        display_dataframe_with_exports(message["content"], idx, title=message.get("title", "SQL Query Report"))
        return

    if message.get("is_code"):
        st.code(message["content"], language="sql")
        return

    if message.get("content"):
        st.markdown(message["content"])

    if message.get("learned_rule"):
        lr = message["learned_rule"]
        st.info(f"🧠 **Auto-learned into Database Knowledge:** `{lr.get('Identifier / Table Name')}` — {lr.get('Column(s) / Logic Rule')}")

    sql_text = message.get("sql")
    if sql_text:
        with st.expander("🔍 View Executed SQL & Details"):
            if message.get("reasoning"):
                st.caption(f"**Plan:** {message['reasoning']}")
            if message.get("selected_tables"):
                st.caption(f"**Pruned Tables ({len(message['selected_tables'])}):** `{', '.join(message['selected_tables'])}`")
            st.code(sql_text, language="sql")
            orig_q = message.get("question")
            if orig_q:
                existing_cats = list(dict.fromkeys(["Saved by You"] + list(get_all_reports().keys()) + ["+ New Category..."]))
                r_cat_col, r_name_col, r_btn_col = st.columns([1.4, 2.2, 1.0])
                save_cat_sel = r_cat_col.selectbox(
                    "Category",
                    options=existing_cats,
                    key=f"save_cat_{idx}",
                    label_visibility="collapsed",
                )
                default_name = orig_q[:60].strip() + ("..." if len(orig_q) > 60 else "")
                report_name = r_name_col.text_input(
                    "Report Name",
                    value=default_name,
                    key=f"report_name_{idx}",
                    label_visibility="collapsed",
                    placeholder="Name this saved report...",
                )
                custom_cat_txt = ""
                if save_cat_sel == "+ New Category...":
                    custom_cat_txt = st.text_input(
                        "New Category",
                        placeholder="Enter new category name (e.g. Monthly Reports)",
                        key=f"save_new_cat_{idx}",
                    )
                target_cat = (custom_cat_txt if save_cat_sel == "+ New Category..." else save_cat_sel).strip() or "Saved by You"
                if r_btn_col.button("⭐ Save Report", key=f"save_sql_{idx}", use_container_width=True):
                    save_custom_report((report_name or orig_q).strip(), sql_text, category=target_cat)
                    st.toast(f"Saved '{(report_name or orig_q).strip()}' under '{target_cat}'!")
                    st.rerun()

    rows = message.get("rows")
    if rows:
        display_dataframe_with_exports(rows, idx, title=message.get("question", "SQL Query Report"))


# Database Knowledge (5-Column Self-Learning Layer)
with st.expander("🧠 Database Knowledge (5-Column Semantic Layer & Auto-Learning)", expanded=st.session_state.show_kb):
    kb_df = knowledge_to_dataframe()
    st.dataframe(kb_df, use_container_width=True, hide_index=True)

    kb_c1, kb_c2, kb_c3 = st.columns([1, 1, 2])
    with kb_c1:
        st.download_button(
            "⬇️ Export Excel (.xlsx)",
            data=export_knowledge_excel_bytes(),
            file_name=f"{active_profile}_database_knowledge.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    with kb_c2:
        st.download_button(
            "⬇️ Export CSV",
            data=export_knowledge_csv_bytes(),
            file_name=f"{active_profile}_database_knowledge.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with kb_c3:
        uploaded_kb = st.file_uploader(
            "Import .xlsx or .csv",
            type=["xlsx", "csv"],
            label_visibility="collapsed",
            key="kb_uploader",
        )
        if uploaded_kb is not None:
            added_n = import_knowledge_file(uploaded_kb.getvalue(), uploaded_kb.name)
            st.success(f"Imported {added_n} new rule(s) into Database Knowledge.")
            st.rerun()

    with st.form("add_kb_rule_form", clear_on_submit=True):
        st.caption("**+ Teach a New Rule**")
        f1, f2, f3 = st.columns([1.2, 1.5, 2])
        new_cat = f1.selectbox(
            "Category",
            ["Core Tables & Data Layer", "Business Logic & KPIs", "System & Integration Rules", "UI Field Schema Mapping"],
        )
        new_ident = f2.text_input("Identifier / Table Name", placeholder="e.g. sales.orders")
        new_rule = f3.text_input("Column(s) / Logic Rule", placeholder="e.g. sales_rep_id -> hr.employees.employee_id")
        f4, f5 = st.columns([2, 2])
        new_desc = f4.text_input("Description / Purpose", placeholder="What this rule means")
        new_notes = f5.text_input("Notes", placeholder="e.g. CRITICAL: ...")
        if st.form_submit_button("Add Rule to Knowledge Base"):
            if new_ident.strip() and new_rule.strip():
                if add_knowledge_entry(new_cat, new_ident, new_rule, new_desc, new_notes):
                    st.success("Rule added to Database Knowledge!")
                    st.rerun()
                else:
                    st.warning("An identical rule already exists.")

# Replay chat history
for i, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        if msg["role"] == "assistant":
            render_assistant_message(msg, i)
        else:
            st.markdown(msg["content"])

# React to user input
can_run_ai = bool(db_url and (ollama_online or gemini_ready))
if db_url:
    prompt = st.chat_input(
        "Ask a question (e.g. 'Top 10 clients by overdue invoice balance' or 'Monthly payroll gross pay by cost center')"
        if can_run_ai
        else "Start Ollama or set GEMINI_API_KEY in .env to ask natural-language questions",
        disabled=not can_run_ai,
    )

    if run_report_clicked and category and selected_report:
        sql_query = all_reports[category][selected_report]
        st.chat_message("user").markdown(f"**Saved Report:** {selected_report}")
        st.session_state.messages.append({"role": "user", "content": f"**Saved Report:** {selected_report}"})

        with st.chat_message("assistant"):
            st.markdown("Running saved SQL query:")
            st.code(sql_query, language="sql")
            st.session_state.messages.append({"role": "assistant", "content": sql_query, "is_code": True})

            try:
                result = execute_query(sql_query)
                rows = result.get("rows") or []
                if rows:
                    st.session_state.messages.append(
                        {"role": "assistant", "content": rows, "is_dataframe": True, "title": selected_report}
                    )
                    display_dataframe_with_exports(rows, len(st.session_state.messages) - 1, title=selected_report)
                else:
                    st.info("Query returned 0 rows.")
                    st.session_state.messages.append({"role": "assistant", "content": "Query returned 0 rows."})
            except Exception as exc:
                st.error(f"Error executing saved query: {exc}")
                st.session_state.messages.append({"role": "assistant", "content": f"Error executing saved query: {exc}"})

    elif prompt and can_run_ai:
        st.chat_message("user").markdown(prompt)
        st.session_state.messages.append({"role": "user", "content": prompt})

        with st.chat_message("assistant"):
            final_state = {}
            last_query = None

            initial_status = (
                f"Querying Cloud Gemini ({gemini_model} · Zero-Data Privacy)..."
                if routing_mode == "cloud_only"
                else f"Thinking locally with Ollama ({ollama_model})..."
            )
            with st.status(initial_status, expanded=True) as status:
                st.caption("⏱️ *Complex queries on local models can take up to **3 minutes** before timing out or escalating.*")
                timer_placeholder = st.empty()
                state_input = {
                    "question": prompt,
                    "schema": "",
                    "selected_tables": [],
                    "allowed_tables": [],
                    "chat_history": list(st.session_state.chat_history),
                    "routing_mode": routing_mode,
                    "ollama_model": ollama_model,
                    "gemini_model": gemini_model,
                    "db_dialect": db_dialect,
                    "fast_mode": fast_mode,
                    "query": None,
                    "reasoning": None,
                    "seen_queries": [],
                    "error_history": [],
                    "result": None,
                    "error": None,
                    "attempts": 0,
                    "reflection_used": False,
                    "cache_hit": False,
                    "active_provider": None,
                    "active_model": None,
                    "escalated": False,
                    "escalation_reason": None,
                    "cloud_data_redacted": False,
                    "latency_ms": 0,
                    "answer": None,
                }
                config = {"configurable": {"thread_id": st.session_state.thread_id}}

                event_queue: queue.Queue = queue.Queue()

                def _run_graph() -> None:
                    try:
                        for ev in graph.stream(state_input, config=config, stream_mode="values"):
                            event_queue.put(("event", ev))
                        event_queue.put(("done", None))
                    except Exception as exc:
                        event_queue.put(("error", exc))

                worker = threading.Thread(target=_run_graph, daemon=True)
                worker.start()
                start_ts = time.perf_counter()

                try:
                    while True:
                        elapsed = int(time.perf_counter() - start_ts)
                        mins, secs = divmod(elapsed, 60)
                        timer_placeholder.markdown(f"⏳ **Elapsed:** `{mins}:{secs:02d}` / `3:00`")
                        try:
                            kind, payload = event_queue.get(timeout=0.5)
                        except queue.Empty:
                            continue

                        if kind == "event":
                            event = payload
                            final_state = event
                            if event.get("escalated"):
                                status.update(
                                    label=f"Escalated to Gemini — schema/SQL only ({event.get('escalation_reason') or 'fallback'})...",
                                    state="running",
                                )
                            if event.get("query") and event["query"] != last_query:
                                last_query = event["query"]
                                prov = event.get("active_provider", "ollama")
                                st.markdown(f"**Generated SQL (Attempt {event.get('attempts', 1)} · {prov}):**")
                                st.code(last_query, language="sql")
                            if event.get("error"):
                                st.warning(f"⚠️ {event['error']}")
                                st.markdown("🔄 *Triggering self-correction...*")
                        elif kind == "error":
                            raise payload
                        elif kind == "done":
                            break

                    timer_placeholder.empty()
                    label = (
                        "Completed via Zero-Data Cloud Gemini SQL escalation!"
                        if final_state.get("escalated")
                        else "Completed locally via Ollama!"
                        if final_state.get("active_provider") == "ollama"
                        else "Query completed!"
                    )
                    status.update(label=label, state="complete", expanded=False)
                except Exception as exc:
                    timer_placeholder.empty()
                    status.update(label="Workflow failed", state="error", expanded=True)
                    st.error(f"Execution Error: {exc}")
                    final_state = {"answer": f"Execution Error: {exc}"}

            answer_text = final_state.get("answer") or ""
            result_rows = (final_state.get("result") or {}).get("rows") or []
            executed_sql = final_state.get("query")
            meta = {
                "provider": final_state.get("active_provider"),
                "model": final_state.get("active_model"),
                "escalated": final_state.get("escalated", False),
                "escalation_reason": final_state.get("escalation_reason"),
                "attempts": final_state.get("attempts", 0),
                "latency_ms": final_state.get("latency_ms", 0),
                "cloud_data_redacted": final_state.get("cloud_data_redacted", False),
            }

            assistant_record = {
                "role": "assistant",
                "content": answer_text,
                "question": prompt,
                "sql": executed_sql,
                "reasoning": final_state.get("reasoning"),
                "selected_tables": final_state.get("selected_tables"),
                "learned_rule": final_state.get("learned_rule"),
                "rows": result_rows,
                "meta": meta,
            }
            st.session_state.messages.append(assistant_record)
            render_assistant_message(assistant_record, len(st.session_state.messages) - 1)

            st.session_state.chat_history.append(
                {
                    "question": prompt,
                    "sql": executed_sql or "",
                    "summary": answer_text[:300],
                }
            )
            st.rerun()
