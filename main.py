import os
import sys
from dotenv import load_dotenv

# Load env variables before other imports so they take effect
load_dotenv()

# Add the current directory to sys.path to allow running from root directory
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from src.graph import graph
from src.db import get_db_schema

def main():
    print("=" * 60)
    print("   SELF-CORRECTING SQL DATABASE AGENT CLI")
    print("=" * 60)
    
    # Check credentials
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        print("[Warning] GEMINI_API_KEY is not set in your environment or .env file.")
        print("Please set the key in the .env file to run the LLM nodes.")
    else:
        print("[Ok] GEMINI_API_KEY is set.")
        
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        print("[Error] DATABASE_URL is not set.")
        sys.exit(1)
    else:
        print(f"[Ok] DATABASE_URL is configured: {db_url}")
        
    # Verify DB schema fetching works
    try:
        schema = get_db_schema()
        table_count = len(schema.split("Table: ")) - 1
        print(f"[Ok] Connected to DB. Discovered {table_count} tables.")
    except Exception as e:
        print(f"[Error] Failed to connect or read database schema: {e}")
        print("Please verify the database is running and the URL is correct.")
        sys.exit(1)
        
    print("\nReady! Ask questions about your database tables.")
    print("Examples:")
    print(" - 'How many offenders are under supervision?'")
    print(" - 'List the first 5 offenders and their release dates.'")
    print(" - 'Which officer is supervising offender with last name Smith?'")
    print("Type 'exit' or 'quit' to end.\n")
    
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
            
        # Run graph
        state_input = {
            "question": question,
            "schema": "",
            "query": None,
            "result": None,
            "error": None,
            "attempts": 0,
            "answer": None
        }
        
        print("\nInvoking LangGraph workflow...")
        try:
            # Stream events to show the execution flow step-by-step
            final_state = None
            for event in graph.stream(state_input, stream_mode="values"):
                final_state = event
                # Keep user updated with current state details
                if event.get("query") and not event.get("answer"):
                    print(f" -> Current SQL: {event['query']}")
                if event.get("error"):
                    print(f" -> Execution Error: {event['error']}")
            
            if final_state and final_state.get("answer"):
                print("\n================ FINAL RESPONSE ================")
                print(final_state["answer"])
                print("================================================\n")
            else:
                print("\n[Error] No final answer generated.")
        except Exception as e:
            print(f"\n[Error] Workflow execution failed: {e}")

if __name__ == "__main__":
    main()
