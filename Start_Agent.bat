@echo off
title Self-Correcting SQL Database Agent Startup
echo ================================================================
echo    STARTING SELF-CORRECTING SQL DATABASE AGENT
echo ================================================================
echo.
cd /d "%~dp0"

if not exist .venv (
    echo [Error] Virtual environment not found. Please make sure the project is fully set up.
    pause
    exit /b
)

echo Starting Web Page Interface...
echo Opening http://localhost:8501 in your browser...
start http://localhost:8501
call .venv\Scripts\streamlit run app.py

pause
