# DirectPass Agent Harness AI Notes

This file is the compact AI/tooling-oriented setup contract for the repository.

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
  verification_runner: "PYTHONPATH=src uv run --locked --no-sync python .agents/skills/verify_task/run.py"
notes:
  - "Python environment is repo-local .venv"
  - "Frontend expects VITE_API_ORIGIN=http://127.0.0.1:8000"
  - "Chat flow requires successful OAuth sign-in"
```

## Internal Harness Notes

This workspace is organized around a single active task recorded in `.agents/state/session_map.json`. The scheduler stays compact, while each detailed task brief lives in `.agents/tasks/` and the current hot brief is mirrored at `.agents/state/active_task.json`.

Run the active task verification gate from the repository root:

```sh
make check
```

The `make check` target executes:

```sh
PYTHONPATH=src uv run --locked --no-sync python .agents/skills/verify_task/run.py
```

`.agents/skills/verify_task/run.py` is the automation loop used by `make check`.

It performs these steps:

1. Reads `.agents/state/session_map.json` as the compact scheduler and resolves the active task through its `task_ref`.
2. Runs the active task's `verification_command`, or the baseline test command when no task is active.
3. If verification fails, writes the captured command output to `.agents/feedback/error.log` and exits with the failing code.
4. If verification passes, clears the previous error log if present.
5. Marks the active scheduler entry and task file `completed`, then writes `last_verified_at`.
6. Activates the next `pending` task if one exists, otherwise sets `active_task_id` to `null`.
7. Recalculates `verified_completion_rate` and regenerates `.agents/state/active_task.json`.
8. Runs `git add` only for the active task's `allowed_paths`, the active task file, and scheduler state files. Set `CHECKPOINT_PATHS` to override this list, or set `DIRECTPASS_CHECKPOINT_ALL=1` to opt into broad `git add .`.

The lower-level verifier at `.agents/skills/verify_task/verify_task.py` can also verify a specific task id:

```sh
PYTHONPATH=src uv run --locked --no-sync python .agents/skills/verify_task/verify_task.py F08_README
```

When called without a task id, it verifies the task named by `.agents/state/session_map.json.active_task_id`.
