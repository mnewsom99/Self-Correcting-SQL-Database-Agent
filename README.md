# Self-Correcting SQL Database Agent

An intelligent, self-correcting SQL Database Agent built with **LangGraph**, **LangChain**, **Gemini API**, and **Streamlit**. 

This agent translates natural language queries into SQL, executes them against a PostgreSQL database, automatically intercepts any database syntax/execution errors, and uses an LLM self-correction loop to rewrite and retry the query until it works.

## Features

- **Natural Language to SQL**: Formulate questions in plain English.
- **Self-Correction Loop**: If a generated SQL query fails, the agent intercepts the database error and asks the LLM to rewrite it up to a maximum number of attempts.
- **Dynamic Schema Inspection**: Reads the database metadata to construct accurate prompt schemas.
- **Streamlit Web UI**: Interactive chat interface to run queries, view generated SQL, see real-time agent execution states/errors, and inspect the database schema.

## Prerequisites

- **Python 3.10+**
- **PostgreSQL**
- **Gemini API Key**

## Getting Started

1. Clone or copy this repository to your local machine.
2. In the `langgraph-sql-agent` directory, create a `.env` file based on `.env.example`:
   ```bash
   GEMINI_API_KEY=your_gemini_api_key_here
   DATABASE_URL=postgresql://user:password@localhost:5432/your_database
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Run the Streamlit application:
   ```bash
   streamlit run app.py
   ```
   Or double-click the `Start_Agent.bat` script on Windows.
