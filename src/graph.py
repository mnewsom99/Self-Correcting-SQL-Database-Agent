from langgraph.graph import StateGraph, END
from src.state import AgentState
from src.nodes import generate_query, execute_query_node, fix_query, format_answer

def route_execution(state: AgentState) -> str:
    """
    Decides the next step after query execution:
    - If there was an error and we have attempts remaining, route to fix_query.
    - Otherwise, route to format_answer.
    """
    if state.get("error"):
        if state.get("attempts", 0) < 3:
            return "fix_query"
        else:
            print("Max correction attempts (3) reached. Routing to formatting.")
            return "format_answer"
    return "format_answer"

# Define the StateGraph workflow
workflow = StateGraph(AgentState)

# Add nodes
workflow.add_node("generate_query", generate_query)
workflow.add_node("execute_query", execute_query_node)
workflow.add_node("fix_query", fix_query)
workflow.add_node("format_answer", format_answer)

# Set entry point
workflow.set_entry_point("generate_query")

# Add edges
workflow.add_edge("generate_query", "execute_query")
workflow.add_edge("fix_query", "execute_query")

# Add conditional edges
workflow.add_conditional_edges(
    "execute_query",
    route_execution,
    {
        "fix_query": "fix_query",
        "format_answer": "format_answer"
    }
)

# Set exit point
workflow.add_edge("format_answer", END)

# Compile the graph
graph = workflow.compile()
