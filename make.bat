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
"%PYTHON%" -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000
exit /b %errorlevel%

:check
"%PYTHON%" .agents\skills\verify_task\verify_task.py F01
exit /b %errorlevel%
