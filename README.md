# DirectPass Agent Harness Runbook

This workspace is organized around a single active task recorded in `.agents/state/session_map.json`. The scheduler stays compact, while each detailed task brief lives in `.agents/tasks/` and the current hot brief is mirrored at `.agents/state/active_task.json`.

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

Vite serves the dashboard on `http://127.0.0.1:5173`. The app reads compact task state from `/api/state` and listens to `/api/stream` for runner metrics.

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
python .agents/skills/verify_task/verify_task.py F08_README
```

When called without a task id, it verifies the task named by `.agents/state/session_map.json.active_task_id`.
