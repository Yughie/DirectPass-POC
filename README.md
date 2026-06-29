# DirectPass Agent Harness Runbook

This workspace is organized around a single active task recorded in `.agents/state/session_map.json`. The harness keeps work in progress to one task, exposes task state over a local API, and uses the verification skill to advance the task ledger only after tests pass.

## Provision Dependencies

Install the Python package and development dependencies from the repository root:

```sh
make setup
```

On Windows hosts without GNU Make, run the mirrored batch target:

```bat
make.bat setup
```

Install the React dashboard dependencies from the frontend directory:

```sh
cd frontend
npm install
```

## Run The Backend API

Start the FastAPI harness from the repository root:

```sh
make dev
```

The backend listens on `http://127.0.0.1:8000`. It exposes `GET /health`, `GET /api/state`, and the WebSocket stream at `/api/stream`.

If you need the direct command, run:

```sh
python -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000
```

## Run The React Frontend

Start the Vite dashboard from the frontend directory:

```sh
cd frontend
npm run dev
```

Vite serves the dashboard on `http://127.0.0.1:5173`. The app reads task state from `/api/state` and listens to `/api/stream` for runner metrics.

## Run Tests And Verification

Run the baseline unit test suite from the repository root:

```sh
make test
```

Run the active task verification gate:

```sh
make check
```

The `make check` target executes:

```sh
python .agents/skills/verify_task/run.py
```

## Verification Loop

`.agents/skills/verify_task/run.py` is the automation loop used by `make check`.

It performs these steps:

1. Runs `make test` from the repository root, or `.\make.bat test` on Windows.
2. If tests fail, writes the captured command output to `.agents/feedback/error.log` and exits with the failing code.
3. If tests pass, clears the previous error log if present.
4. Reads `.agents/state/session_map.json` and finds `active_task_id`.
5. Requires the active task to have status `activated`.
6. Marks the active task `completed` and writes `last_verified_at`.
7. Activates the next `pending` task if one exists, otherwise sets `active_task_id` to `null`.
8. Recalculates `verified_completion_rate`.
9. Runs `git add .` and creates an automated checkpoint commit. Set `CHECKPOINT_PATHS` to an OS path-list when a dirty worktree requires a narrower checkpoint.

The lower-level verifier at `.agents/skills/verify_task/verify_task.py` can also verify a specific task id:

```sh
python .agents/skills/verify_task/verify_task.py F08
```

When called without a task id, it verifies the task named by `.agents/state/session_map.json.active_task_id`.
