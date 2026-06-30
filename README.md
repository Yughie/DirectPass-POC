# DirectPass Agent Harness

DirectPass is a local proof-of-concept harness with:

- a Python FastAPI backend
- a React/Vite frontend
- a local OAuth callback listener for ChatGPT sign-in

If you just cloned this repo and want to run it yourself, follow this file.

If you want the AI/tooling-oriented setup contract, see [README.ai.md](/C:/Users/extpeyu/Project/DirectPass-POC/README.ai.md).

## Human Quickstart

### Before you start

You need these installed first:

- Python `3.11`
- [`uv`](https://docs.astral.sh/uv/)
- Node.js `18+`
- `npm`

You also need these local ports available:

- `8000` for the backend API
- `5173` for the frontend
- `1455` for the local auth callback listener

### Important Windows note

If you are using PowerShell on Windows:

- `make setup` will not work unless you installed GNU Make separately
- `make.bat setup` often needs to be run as `.\make.bat setup`

So on Windows, use the batch file with the `.\` prefix.

### After cloning

1. Open a terminal in the repo root.
2. Install the Python environment.
3. Install the frontend packages.
4. Start the app.

### Step 1: Install the Python environment

Linux/macOS:

```sh
make setup
```

Windows PowerShell:

```powershell
.\make.bat setup
```

Install [`uv`](https://docs.astral.sh/uv/) on the machine before setting up the backend.

This creates the repo-local `.venv` from `pyproject.toml` and `uv.lock`.

### Step 2: Install the frontend packages

```sh
cd frontend
npm install
```

### Step 3: Run the full app

Linux/macOS:

```sh
make dev
```

Windows PowerShell:

```powershell
.\make.bat dev
```

This starts:

- backend API at `http://127.0.0.1:8000`
- frontend at `http://127.0.0.1:5173`
- auth callback listener at `http://localhost:1455/auth/callback`

Open `http://127.0.0.1:5173`.

### Step 4: Use the app

1. Open the frontend in your browser.
2. Click `Connect ChatGPT Account` if you want the full chat flow.
3. Finish the browser sign-in flow.
4. Return to the chat view and send a message.

Without sign-in, the app shell can still load, but ChatGPT-backed chat requests will not complete successfully.

## Useful Commands

### Run tests

Linux/macOS:

```sh
make test
```

Windows PowerShell:

```powershell
.\make.bat test
```

### Backend only

```sh
PYTHONPATH=src uv run --locked --no-sync python -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000
```

### Frontend only

```sh
cd frontend
npm run dev -- --port 5173
```

The frontend reads `VITE_API_ORIGIN`, which defaults to `http://127.0.0.1:8000`.

## Why `make setup` might fail

Common reasons:

- You are on Windows and do not have GNU Make installed.
- You ran `make.bat setup` in PowerShell without the `.\` prefix.
- `uv` is not installed yet.
- You are not running the command from the repository root.

Quick fixes:

- Windows PowerShell: run `.\make.bat setup`
- Linux/macOS: run `make setup`
- If `uv` is missing, install it first, then rerun setup

## Repo Notes

This repository also contains an internal `.agents/` task verification harness. Human setup instructions are kept in this README, while AI/tooling-oriented instructions live in [README.ai.md](/C:/Users/extpeyu/Project/DirectPass-POC/README.ai.md).

If you maintain the repo and need the internal verifier directly, use:

```sh
PYTHONPATH=src uv run --locked --no-sync python .agents/skills/verify_task/run.py
```
