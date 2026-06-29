# Startup Readiness Checklist

## Entrypoints

- `make setup` installs the local Python package with development dependencies.
- `make test` runs the standard-library unittest suite.
- `make dev` starts the FastAPI harness at `http://127.0.0.1:8000`.
- `make check` executes the verification command from the active task brief.
- `make.bat` mirrors these targets on Windows hosts that do not have GNU Make installed.

## Directories

- `agent_harness/` contains the runnable FastAPI environment shell.
- `tests/` contains verifiable baseline tests.
- `.agents/skills/verify_task/` contains the Codex-native verification skill.
- `.agents/state/` contains the compact scheduler and active task hot brief.
- `.agents/tasks/` contains detailed per-task briefs.
- `.agents/feedback/` contains verification failure telemetry.

## Locked Baseline Versions

- Python: `>=3.11`
- Package backend: `setuptools>=69`
- FastAPI: `>=0.115,<1.0`
- Uvicorn: `>=0.30,<1.0`
- Test runner: Python standard-library `unittest`

## Readiness Criteria

- Session map stays compact and points to task detail files through `task_ref`.
- If a task is active, exactly one scheduler entry has status `activated`.
- Baseline tests exit with code `0`.
- Verification failures are written to `.agents/feedback/`.
- A git checkpoint is created after the initialization loop passes.
