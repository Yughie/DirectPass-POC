@echo off
setlocal

if "%PYTHON%"=="" set "PYTHON=python"
set "TARGET=%~1"

if "%TARGET%"=="" goto help
if "%TARGET%"=="setup" goto setup
if "%TARGET%"=="test" goto test
if "%TARGET%"=="dev" goto dev
if "%TARGET%"=="check" goto check

:help
echo Usage: make [setup^|test^|dev^|check]
exit /b 2

:setup
"%PYTHON%" -m pip install --upgrade pip
if errorlevel 1 exit /b %errorlevel%
"%PYTHON%" -m pip install -e ".[dev]"
exit /b %errorlevel%

:test
set "PYTHONPATH=src;%PYTHONPATH%"
"%PYTHON%" -m unittest discover -s tests -p "test_*.py"
exit /b %errorlevel%

:dev
set "PYTHONPATH=src;%PYTHONPATH%"
set "VITE_API_ORIGIN=http://127.0.0.1:8000"
start "DirectPass Backend" cmd /k ""%PYTHON%" -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000"
start "DirectPass Auth Listener" cmd /k ""%PYTHON%" -m uvicorn agent_harness.app:auth_listener_app --reload --host 127.0.0.1 --port 1455"
start "DirectPass Frontend" cmd /k "cd /d frontend && set VITE_API_ORIGIN=http://127.0.0.1:8000&& npm run dev -- --port 5173"
echo Backend: http://127.0.0.1:8000
echo Auth Listener: http://localhost:1455
echo Frontend: http://127.0.0.1:5173
exit /b 0

:check
"%PYTHON%" .agents\skills\verify_task\run.py
exit /b %errorlevel%
