import os
import sys
import streamlit as st
from dotenv import load_dotenv

# Load env variables before other imports
load_dotenv()

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from src.graph import graph
from src.db import get_db_schema

# Set page config
st.set_page_config(
    page_title="SQL Database Agent",
    page_icon="🤖",
    layout="wide"
)

st.title("🤖 Self-Correcting SQL Database Agent")
st.markdown("Query the **Parole Officer POC** database in natural language. The agent generates SQL, executes it, catches database errors, and automatically self-corrects them using LangGraph.")

# Check for API Key & Database URL
api_key = os.getenv("GEMINI_API_KEY")
db_url = os.getenv("DATABASE_URL")

if not api_key:
    st.error("🔑 **GEMINI_API_KEY** is not set in `.env`. Please add it to start using the agent.")
if not db_url:
    st.error("💾 **DATABASE_URL** is not set in `.env`.")

# Sidebar Configuration
with st.sidebar:
    st.header("⚙️ Settings")
    st.info(f"**Database:** `{db_url.split('@')[-1] if db_url else 'Not connected'}`")
    st.info(f"**Model:** `{os.getenv('LLM_MODEL', 'gemini-2.5-flash')}`")
    
    st.header("📋 Database Schema")
    if db_url:
        if st.button("Inspect Dynamic Schema"):
            try:
                schema_str = get_db_schema()
                # Parse schema_str to show tables nicely
                tables = schema_str.split("\n\n")
                st.success(f"Successfully loaded {len(tables)} tables!")
                for table in tables:
                    lines = table.split("\n")
                    table_name = lines[0].replace("Table: ", "")
                    with st.expander(f"📁 {table_name}"):
                        st.text("\n".join(lines[1:]))
            except Exception as e:
                st.error(f"Error reading schema: {e}")
    else:
        st.warning("No database URL set.")

# Initialize chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display chat messages from history on app rerun
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# React to user input
if api_key and db_url:
    if prompt := st.chat_input("Ask a question (e.g. 'How many offenders are under active supervision?')"):
        # Display user message
        st.chat_message("user").markdown(prompt)
        st.session_state.messages.append({"role": "user", "content": prompt})
        
        # Display assistant response placeholder
        with st.chat_message("assistant"):
            # Create a status container to display reasoning steps
            with st.status("Analyzing question...", expanded=True) as status:
                state_input = {
                    "question": prompt,
                    "schema": "",
                    "query": None,
                    "result": None,
                    "error": None,
                    "attempts": 0,
                    "answer": None
                }
                
                final_answer = ""
                last_query = None
                
                try:
                    for event in graph.stream(state_input, stream_mode="values"):
                        # Log SQL generation
                        if event.get("query") and event["query"] != last_query:
                            last_query = event["query"]
                            st.markdown(f"**Generated SQL Query (Attempt {event.get('attempts', 1)}):**")
                            st.code(last_query, language="sql")
                        
                        # Log database errors and self-correction trigger
                        if event.get("error"):
                            st.error(f"⚠️ **Database Error:** {event['error']}")
                            st.markdown("🔄 *Triggering self-correction loop...*")
                            
                        if event.get("answer"):
                            final_answer = event["answer"]
                            
                    status.update(label="Query executed successfully!", state="complete", expanded=False)
                except Exception as e:
                    status.update(label="Workflow failed", state="error", expanded=True)
                    st.error(f"Execution Error: {e}")
            
            # Print the final formatted answer to the chat
            if final_answer:
                st.markdown(final_answer)
                st.session_state.messages.append({"role": "assistant", "content": final_answer})
