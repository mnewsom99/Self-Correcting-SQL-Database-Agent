import os
import sys
import uuid

from dotenv import load_dotenv

# Load env variables before other imports so they take effect
load_dotenv()

# Add the current directory to sys.path to allow running from root directory
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from src.db import get_table_names, mask_database_url
from src.graph import graph
from src.llm_router import check_ollama_health, has_gemini_api_key
from src.privacy import allow_cloud_data_synthesis


def main():
    print("=" * 64)
    print("   SELF-CORRECTING SQL DATABASE AGENT CLI (LOCAL-FIRST)")
    print("=" * 64)

    # Check local Ollama + optional cloud Gemini fallback
    ollama_online, ollama_models = check_ollama_health()
    default_ollama = os.getenv("OLLAMA_MODEL", "qwen3-fast:8b")
    if ollama_online:
        print(f"[Ok] Local Ollama online (default: {default_ollama}, available: {', '.join(ollama_models)})")
    else:
        print("[Warning] Local Ollama is not reachable at OLLAMA_BASE_URL.")

    if has_gemini_api_key():
        print(f"[Ok] Cloud fallback enabled (Gemini: {os.getenv('GEMINI_FALLBACK_MODEL', 'gemini-2.5-flash')})")
    else:
        print("[Info] GEMINI_API_KEY not set — running in local-only mode (no cloud escalation).")

    if not ollama_online and not has_gemini_api_key():
        print("[Error] No LLM backend available. Start Ollama or configure GEMINI_API_KEY in .env.")
        sys.exit(1)

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        print("[Error] DATABASE_URL is not set.")
        sys.exit(1)
    print(f"[Ok] DATABASE_URL is configured: {mask_database_url(db_url)}")

    # Verify DB schema fetching works
    try:
        tables = get_table_names()
        print(f"[Ok] Connected to DB. Discovered {len(tables)} tables.")
    except Exception as e:
        print(f"[Error] Failed to connect or read database schema: {e}")
        print("Please verify the database is running and the URL is correct.")
        sys.exit(1)

    privacy_status = "DISABLED (cloud synthesis allowed)" if allow_cloud_data_synthesis() else "ACTIVE (Zero-Data Cloud Escalation)"
    print(f"[Ok] Privacy Shield: {privacy_status}")

    print("\nReady! Ask questions about your database tables (multi-turn follow-ups supported).")
    print("Examples:")
    print(" - 'What tables are in this database?'")
    print(" - 'Top 10 clients by overdue invoice balance'")
    print(" - 'Show monthly payroll gross pay by cost center for 2026'")
    print(" - 'Which products are below their reorder point?'")
    print("Type 'clear' to reset conversation memory, or 'exit'/'quit' to end.\n")

    chat_history: list[dict[str, str]] = []
    thread_id = str(uuid.uuid4())

    while True:
        try:
            question = input("\nQuestion: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting...")
            break

        if not question:
            continue
        if question.lower() in ("exit", "quit"):
            print("Exiting...")
            break
        if question.lower() == "clear":
            chat_history.clear()
            thread_id = str(uuid.uuid4())
            print("[Ok] Conversation memory cleared.")
            continue

        state_input = {
            "question": question,
            "schema": "",
            "allowed_tables": [],
            "chat_history": list(chat_history),
            "query": None,
            "reasoning": None,
            "seen_queries": [],
            "result": None,
            "error": None,
            "attempts": 0,
            "reflection_used": False,
            "active_provider": None,
            "active_model": None,
            "escalated": False,
            "escalation_reason": None,
            "latency_ms": 0,
            "answer": None,
        }
        config = {"configurable": {"thread_id": thread_id}}

        print("\nInvoking LangGraph workflow...")
        try:
            final_state = None
            last_sql = None
            for event in graph.stream(state_input, config=config, stream_mode="values"):
                final_state = event
                if event.get("query") and event["query"] != last_sql:
                    last_sql = event["query"]
                    prov = event.get("active_provider", "ollama")
                    print(f" -> SQL (Attempt {event.get('attempts', 1)} · {prov}): {last_sql}")
                if event.get("error"):
                    print(f" -> Feedback/Error: {event['error']}")

            if final_state and final_state.get("answer"):
                prov = final_state.get("active_provider", "unknown")
                model = final_state.get("active_model", "unknown")
                esc = (
                    f" [ESCALATED: {final_state.get('escalation_reason')}]"
                    if final_state.get("escalated")
                    else ""
                )
                print(f"\n================ FINAL RESPONSE ({prov}:{model}{esc}) ================")
                print(final_state["answer"])
                print("======================================================================\n")
                chat_history.append(
                    {
                        "question": question,
                        "sql": final_state.get("query") or "",
                        "summary": final_state["answer"][:300],
                    }
                )
            else:
                print("\n[Error] No final answer generated.")
        except Exception as e:
            print(f"\n[Error] Workflow execution failed: {e}")


if __name__ == "__main__":
    main()
