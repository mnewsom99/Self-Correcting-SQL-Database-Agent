import os
import sys
import streamlit as st
from dotenv import load_dotenv

# Load env variables before other imports
load_dotenv()

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from src.graph import graph
from src.db import get_db_schema, execute_query
from src.reports import SAVED_REPORTS
from src.export import df_to_csv_bytes, df_to_excel_bytes, df_to_json_bytes, df_to_pdf_bytes
import pandas as pd

# Set page config
st.set_page_config(
    page_title="SQL Database Agent",
    page_icon="🤖",
    layout="wide"
)

# Custom CSS to match ParoleOS theme
st.markdown("""
<style>
    /* Main background */
    .stApp {
        background-color: #f5f3ff;
    }
    
    /* Sidebar */
    section[data-testid="stSidebar"] {
        background-color: #ede9fe;
        border-right: 1px solid #ddd6fe;
    }
    
    /* Text colors */
    .stMarkdown, .stText, h1, h2, h3, h4, h5, h6, label {
        color: #1e1b4b !important;
    }
    
    /* White containers for dataframes and chat */
    .stChatMessage {
        background-color: #ffffff;
        border-radius: 10px;
        padding: 1rem;
        box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        margin-bottom: 1rem;
        border: 1px solid #e5e7eb;
    }
    
    /* Buttons */
    button[data-testid="baseButton-primary"] {
        background-color: #6d28d9 !important;
        color: white !important;
        border: none !important;
        border-radius: 6px !important;
        font-weight: 600 !important;
    }
    button[data-testid="baseButton-primary"]:hover {
        background-color: #5b21b6 !important;
    }
    
    /* Headers */
    h1 {
        font-weight: 800 !important;
        color: #5b21b6 !important;
    }
    
    /* Print Optimizations */
    @media print {
        /* Hide sidebar, top header, chat input, and interactive elements */
        section[data-testid="stSidebar"],
        header[data-testid="stHeader"],
        div[data-testid="stChatInput"],
        button {
            display: none !important;
        }
        
        /* Force white background and remove shadows */
        .stApp, .stApp > header {
            background-color: white !important;
        }
        
        .stChatMessage {
            box-shadow: none !important;
            border: none !important;
            padding: 0 !important;
        }
    }
</style>
""", unsafe_allow_html=True)

st.title("🤖 ParoleOS SQL Agent")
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
        
    st.divider()
    st.header("📊 Saved SQL Reports")
    
    category = st.selectbox("Category", list(SAVED_REPORTS.keys()))
    report_options = list(SAVED_REPORTS[category].keys())
        
    selected_report = st.selectbox("Select Report", report_options)
    run_report_clicked = st.button("Run Saved Report", type="primary", use_container_width=True)

# Initialize chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display chat messages from history on app rerun
def display_dataframe_with_exports(data, message_index):
    df = pd.DataFrame(data)
    st.dataframe(df)
    
    with st.expander("💾 Export Options"):
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            csv = df_to_csv_bytes(df)
            st.download_button("Download CSV", data=csv, file_name=f"report_{message_index}.csv", mime="text/csv", key=f"csv_{message_index}", use_container_width=True)
            
        with col2:
            excel = df_to_excel_bytes(df)
            st.download_button("Download Excel", data=excel, file_name=f"report_{message_index}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=f"xls_{message_index}", use_container_width=True)
            
        with col3:
            json_data = df_to_json_bytes(df)
            st.download_button("Download JSON", data=json_data, file_name=f"report_{message_index}.json", mime="application/json", key=f"json_{message_index}", use_container_width=True)
            
        with col4:
            pdf = df_to_pdf_bytes(df)
            st.download_button("Download PDF", data=pdf, file_name=f"report_{message_index}.pdf", mime="application/pdf", key=f"pdf_{message_index}", use_container_width=True)

for i, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        if message.get("is_dataframe"):
            display_dataframe_with_exports(message["content"], i)
        elif message.get("is_code"):
            st.code(message["content"], language="sql")
        else:
            st.markdown(message["content"])

# React to user input
if api_key and db_url:
    prompt = st.chat_input("Ask a question (e.g. 'How many offenders are under active supervision?')")
    
    if run_report_clicked:
        sql_query = SAVED_REPORTS[category][selected_report]
        
        # Display user message
        st.chat_message("user").markdown(f"**Saved Report:** {selected_report}")
        st.session_state.messages.append({"role": "user", "content": f"**Saved Report:** {selected_report}"})
        
        with st.chat_message("assistant"):
            st.markdown("Running saved SQL query:")
            st.code(sql_query, language="sql")
            st.session_state.messages.append({"role": "assistant", "content": sql_query, "is_code": True})
            
            try:
                # Use the imported execute_query function
                result = execute_query(sql_query)
                if result["status"] == "success" and "rows" in result:
                    if len(result["rows"]) > 0:
                        # Append first to get the correct index
                        st.session_state.messages.append({"role": "assistant", "content": result["rows"], "is_dataframe": True})
                        display_dataframe_with_exports(result["rows"], len(st.session_state.messages) - 1)
                    else:
                        st.info("Query returned 0 rows.")
                        st.session_state.messages.append({"role": "assistant", "content": "Query returned 0 rows."})
            except Exception as e:
                st.error(f"Error executing saved query: {e}")
                st.session_state.messages.append({"role": "assistant", "content": f"Error executing saved query: {e}"})
                
    elif prompt:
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
