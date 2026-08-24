@echo off
title Self-Correcting SQL Database Agent Startup
echo ================================================================
echo    STARTING SELF-CORRECTING SQL DATABASE AGENT
echo ================================================================
echo.
cd /d "%~dp0\langgraph-sql-agent"

if not exist .venv (
    echo [Error] Virtual environment not found. Please make sure the project is fully set up.
    pause
    exit /b
)

echo  Please choose an interface option:
echo  [1] Start Web Page Interface (Streamlit)
echo  [2] Start Command Line Interface (CLI)
echo.

set /p choice="Enter your choice (1 or 2): "

if "%choice%"=="1" goto launch_web
if "%choice%"=="2" goto launch_cli

echo.
echo  Invalid choice. Exiting...
timeout /t 3 >nul
exit /b

:launch_web
echo.
echo  Starting Web Page Interface...
echo  Opening http://localhost:8501 in your browser...
start http://localhost:8501
call .venv\Scripts\streamlit run app.py
goto end

:launch_cli
echo.
echo  Starting Command Line Interface (CLI)...
call .venv\Scripts\python main.py
goto end

:end
pause
