import os
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage
from src.state import AgentState
from src.db import get_db_schema, execute_query

# Initialize Gemini LLM
# Model can be configured via environment variable
MODEL_NAME = os.getenv("LLM_MODEL", "gemini-1.5-flash")
llm = ChatGoogleGenerativeAI(model=MODEL_NAME, temperature=0)

def clean_sql(query_str: str) -> str:
    """
    Cleans up any markdown code block wrappers from the SQL query.
    """
    cleaned = query_str.strip()
    if cleaned.startswith("```sql"):
        cleaned = cleaned[6:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    # Remove any trailing semicolons or whitespace
    return cleaned.strip()

def generate_query(state: AgentState) -> dict:
    """
    Generates a SQL query based on the user question and database schema.
    """
    print(f"\n--- [Node: generate_query] Attempt {state['attempts'] + 1} ---")
    schema = state["schema"]
    if not schema:
        schema = get_db_schema()
        
    system_prompt = (
        "You are an expert PostgreSQL developer. Given the database schema, "
        "your job is to write a PostgreSQL SQL query that answers the user's question.\n"
        "Return ONLY the raw SQL query. Do not wrap it in markdown code blocks, "
        "do not write explanations, and do not include any other text."
    )
    
    user_prompt = f"Database Schema:\n{schema}\n\nUser Question: {state['question']}\n\nSQL Query:"
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt)
    ]
    
    response = llm.invoke(messages)
    query = clean_sql(response.content)
    print(f"Generated SQL:\n{query}")
    
    return {
        "query": query,
        "attempts": state["attempts"] + 1,
        "schema": schema
    }

def execute_query_node(state: AgentState) -> dict:
    """
    Executes the generated SQL query. Captures output or database errors.
    """
    print("\n--- [Node: execute_query] ---")
    query = state["query"]
    
    if not query:
        return {"error": "No query generated."}
        
    try:
        execution_result = execute_query(query)
        print("Query executed successfully.")
        return {
            "result": execution_result,
            "error": None
        }
    except Exception as e:
        error_msg = str(e)
        print(f"Execution Error: {error_msg}")
        return {
            "error": error_msg
        }

def fix_query(state: AgentState) -> dict:
    """
    Fixes a failing SQL query based on the database error message and schema.
    """
    print(f"\n--- [Node: fix_query] Attempt {state['attempts'] + 1} ---")
    
    system_prompt = (
        "You are an expert PostgreSQL developer. A SQL query you previously generated "
        "failed to run due to a database error. Using the database schema, the invalid query, "
        "and the error message, generate a corrected PostgreSQL SQL query that answers the user's question.\n"
        "Return ONLY the raw corrected SQL query. Do not wrap it in markdown code blocks, "
        "do not write explanations, and do not include any other text."
    )
    
    user_prompt = (
        f"Database Schema:\n{state['schema']}\n\n"
        f"User Question: {state['question']}\n\n"
        f"Failing SQL Query:\n{state['query']}\n\n"
        f"Database Error:\n{state['error']}\n\n"
        f"Corrected SQL Query:"
    )
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt)
    ]
    
    response = llm.invoke(messages)
    fixed_query = clean_sql(response.content)
    print(f"Corrected SQL:\n{fixed_query}")
    
    return {
        "query": fixed_query,
        "attempts": state["attempts"] + 1
    }

def format_answer(state: AgentState) -> dict:
    """
    Synthesizes the final answer using the query results, or reports the final failure.
    """
    print("\n--- [Node: format_answer] ---")
    
    if state["error"]:
        # If we reached here with an error, it means we hit max attempts
        system_prompt = (
            "You are a helpful database assistant. You were unable to successfully run a SQL query "
            "to answer the user's question. Formulate a polite natural language explanation of the issue "
            "and what went wrong, referencing the user's question and the error."
        )
        user_prompt = (
            f"User Question: {state['question']}\n"
            f"Failing SQL Query: {state['query']}\n"
            f"Database Error: {state['error']}\n"
        )
    else:
        system_prompt = (
            "You are a helpful database assistant. Formulate a natural language answer to the user's question "
            "based on the provided SQL query and the query results. Present the data clearly (e.g., using "
            "bullet points, tables, or a short summary where appropriate)."
        )
        user_prompt = (
            f"User Question: {state['question']}\n"
            f"Executed SQL Query: {state['query']}\n"
            f"Query Results:\n{state['result']}\n"
        )
        
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt)
    ]
    
    response = llm.invoke(messages)
    answer = response.content
    print(f"Final Answer:\n{answer}")
    
    return {
        "answer": answer
    }
