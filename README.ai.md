# DirectPass Agent Harness AI Notes

This file is the compact AI/tooling-oriented setup contract for the repository.
For operating rules, task focus, modification boundaries, and documentation expectations, follow `AGENTS.md`.

## Setup Contract

```yaml
project: DirectPass Agent Harness
runtime:
  python: "3.11"
  node: "18+"
required_tools:
  - uv
  - npm
setup:
  - run: "make setup"
    windows_powershell_fallback: ".\\make.bat setup"
  - run: "cd frontend && npm install"
run:
  - purpose: backend_and_frontend
    run: "make dev"
    windows_powershell_fallback: ".\\make.bat dev"
services:
  backend_api: "http://127.0.0.1:8000"
  frontend: "http://127.0.0.1:5173"
  auth_callback_listener: "http://localhost:1455/auth/callback"
tests:
  - run: "make test"
    windows_powershell_fallback: ".\\make.bat test"
verification:
  - run: "make check"
    windows_powershell_fallback: ".\\make.bat check"
direct_commands:
  backend_only: "PYTHONPATH=src uv run --locked --no-sync python -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000"
notes:
  - "Python environment is repo-local .venv"
  - "Frontend expects VITE_API_ORIGIN=http://127.0.0.1:8000"
  - "Chat flow requires successful OAuth sign-in"
```

## AI Operating Notes

AI contributors should implement the current user-requested task only. Do not use legacy scheduler files as the source of truth for new work unless the user explicitly asks for internal harness maintenance.

Use `AGENTS.md` as the routing and operating guide. Use this file for setup, service endpoints, and verification commands.

Legacy `.agents/` files remain in the repository for historical/internal harness context. Runtime product state belongs under `.directpass/state/` by default and may be overridden with `DIRECTPASS_STATE_DIR`.
