"""Golden SQL evaluation script comparing agent execution against the active profile's reports."""

from __future__ import annotations

import os
import sys
import uuid

from dotenv import load_dotenv

load_dotenv()
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.db import execute_query
from src.graph import graph
from src.reports import get_active_profile, load_profile_reports


def main() -> None:
    profile = get_active_profile()
    reports_by_cat = load_profile_reports(profile)
    print(f"Evaluating profile: {profile}")

    total = 0
    succeeded = 0
    local_only = 0
    escalated = 0
    exact_rowcount_match = 0

    for category, reports in reports_by_cat.items():
        print(f"\n=== Category: {category} ===")
        for question, golden_sql in reports.items():
            total += 1
            golden_res = execute_query(golden_sql)
            golden_rows = golden_res.get("rows") or []

            state_input = {
                "question": question,
                "attempts": 0,
                "chat_history": [],
                "seen_queries": [],
                "error_history": [],
                "reflection_used": False,
                "escalated": False,
                "cloud_data_redacted": False,
                "latency_ms": 0,
            }
            config = {"configurable": {"thread_id": str(uuid.uuid4())}}
            final_state = graph.invoke(state_input, config=config)

            agent_rows = (final_state.get("result") or {}).get("rows") or []
            ok = not final_state.get("error") and final_state.get("result") is not None
            if ok:
                succeeded += 1
            if final_state.get("escalated"):
                escalated += 1
            elif ok:
                local_only += 1
            if ok and len(agent_rows) == len(golden_rows):
                exact_rowcount_match += 1

            status = "PASS" if ok else "FAIL"
            prov = final_state.get("active_provider", "?")
            print(
                f"[{status}] ({prov}, attempts={final_state.get('attempts')}, "
                f"rows={len(agent_rows)}/{len(golden_rows)}) {question}"
            )

    print("\n" + "=" * 60)
    print(f"Total: {total} | Executed OK: {succeeded}/{total} | Rowcount Match: {exact_rowcount_match}/{total}")
    print(f"Resolved Locally (Ollama): {local_only}/{total} | Escalated to Gemini: {escalated}/{total}")
    print("=" * 60)


if __name__ == "__main__":
    main()
