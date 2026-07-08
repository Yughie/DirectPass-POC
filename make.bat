@echo off
setlocal

if "%UV%"=="" set "UV=uv"
if "%UV_CACHE_DIR%"=="" set "UV_CACHE_DIR=.uv-cache"
set "TARGET=%~1"

if "%TARGET%"=="" goto help
if "%TARGET%"=="setup" goto setup
if "%TARGET%"=="test" goto test
if "%TARGET%"=="frontend-build" goto frontend_build
if "%TARGET%"=="dev" goto dev
if "%TARGET%"=="check" goto check

:help
echo Usage: make [setup^|test^|frontend-build^|dev^|check]
exit /b 2

:setup
call :require_uv
if errorlevel 1 exit /b %errorlevel%
"%UV%" sync --group dev
exit /b %errorlevel%

:test
call :require_venv
if errorlevel 1 exit /b %errorlevel%
set "PYTHONPATH=src;%PYTHONPATH%"
"%UV%" run --locked --no-sync python -m unittest discover -s tests -p "test_*.py"
exit /b %errorlevel%

:frontend_build
pushd frontend
call npm run build
set "BUILD_EXIT=%ERRORLEVEL%"
popd
exit /b %BUILD_EXIT%

:dev
call :require_venv
if errorlevel 1 exit /b %errorlevel%
set "PYTHONPATH=src;%PYTHONPATH%"
set "VITE_API_ORIGIN=http://127.0.0.1:8000"
start "DirectPass Backend" cmd /k "set PYTHONPATH=src;%PYTHONPATH%&& set UV_CACHE_DIR=%UV_CACHE_DIR%&& call ""%UV%"" run --locked --no-sync python -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000"
start "DirectPass Auth Listener" cmd /k "set PYTHONPATH=src;%PYTHONPATH%&& call ""%UV%"" run --locked --no-sync python -m uvicorn agent_harness.app:auth_listener_app --host localhost --port 1455"
start "DirectPass Frontend" cmd /k "cd /d frontend && set VITE_API_ORIGIN=http://127.0.0.1:8000&& npm run dev -- --port 5173"
echo Backend: http://127.0.0.1:8000
echo Auth Callback: http://localhost:1455/auth/callback
echo Frontend: http://127.0.0.1:5173
exit /b 0

:check
call "%~f0" test
if errorlevel 1 exit /b %errorlevel%
call "%~f0" frontend-build
exit /b %errorlevel%

:require_uv
"%UV%" --version >nul 2>nul
if errorlevel 1 (
  echo uv is required. Install it, then run "make.bat setup".
  exit /b 1
)
exit /b 0

:require_venv
call :require_uv
if errorlevel 1 exit /b %errorlevel%
if not exist ".venv\Scripts\python.exe" (
  echo Project environment missing. Run "make.bat setup" first.
  exit /b 1
)
exit /b 0
