from __future__ import annotations

import json
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
SESSION_MAP = ROOT / ".agents" / "state" / "session_map.json"
FEEDBACK_DIR = ROOT / ".agents" / "feedback"
ERROR_LOG = FEEDBACK_DIR / "error.log"
COMMIT_MESSAGE = "harness: automated checkpoint for completed task"


def main() -> int:
    try:
        test_result = run_command(test_command())
        if test_result.returncode != 0:
            write_failure_log(test_result)
            return test_result.returncode

        clear_error_log()
        session = read_session_map()
        if session.get("active_task_id") is None:
            validate_completed_session(session)
        else:
            complete_active_task(session)
            write_session_map(session)

        run_command(["git", "add", *checkpoint_paths()], check=True)
        run_command(["git", "commit", "-m", COMMIT_MESSAGE], check=True)
        return 0
    except Exception:
        write_exception_log()
        return 1


def run_command(command: str | list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    shell = isinstance(command, str)
    result = subprocess.run(
        command,
        cwd=ROOT,
        shell=shell,
        text=True,
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            f"Command failed with exit code {result.returncode}: {format_command(command)}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result


def format_command(command: str | list[str]) -> str:
    if isinstance(command, str):
        return command
    return " ".join(command)


def test_command() -> str:
    if os.name == "nt":
        return r".\make.bat test"
    return "make test"


def checkpoint_paths() -> list[str]:
    configured = os.environ.get("CHECKPOINT_PATHS")
    if not configured:
        return ["."]
    return [path for path in configured.split(os.pathsep) if path]


def read_session_map() -> dict[str, Any]:
    return json.loads(SESSION_MAP.read_text(encoding="utf-8"))


def write_session_map(session: dict[str, Any]) -> None:
    SESSION_MAP.write_text(json.dumps(session, indent=2) + "\n", encoding="utf-8")


def validate_completed_session(session: dict[str, Any]) -> None:
    incomplete = [
        task.get("id")
        for task in session.get("tasks", [])
        if task.get("status") != "completed"
    ]
    if incomplete:
        raise RuntimeError(f"No active task, but incomplete tasks remain: {incomplete}")


def complete_active_task(session: dict[str, Any]) -> None:
    active_task_id = session.get("active_task_id")
    tasks = session.get("tasks", [])
    active_index = None

    for index, task in enumerate(tasks):
        if task.get("id") == active_task_id and task.get("status") == "activated":
            active_index = index
            break

    if active_index is None:
        raise RuntimeError(f"Active task not found: {active_task_id}")

    active_task = tasks[active_index]
    if active_task.get("status") != "activated":
        raise RuntimeError(f"Active task {active_task_id} is not activated")

    active_task["status"] = "completed"
    active_task["last_verified_at"] = datetime.now(timezone.utc).isoformat()

    next_task = None
    for task in tasks[active_index + 1 :]:
        if task.get("status") == "pending":
            next_task = task
            break

    if next_task is None:
        session["active_task_id"] = None
    else:
        next_task["status"] = "activated"
        session["active_task_id"] = next_task["id"]

    session["verified_completion_rate"] = completion_rate(tasks)


def completion_rate(tasks: list[dict[str, Any]]) -> float:
    if not tasks:
        return 0.0
    completed = sum(1 for task in tasks if task.get("status") == "completed")
    return round(completed / len(tasks), 4)


def write_failure_log(result: subprocess.CompletedProcess[str]) -> None:
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    ERROR_LOG.write_text(
        "\n".join(
            [
                f"captured_at={datetime.now(timezone.utc).isoformat()}",
                f"command={format_command(test_command())}",
                f"exit_code={result.returncode}",
                "",
                "[stdout]",
                result.stdout,
                "[stderr]",
                result.stderr,
            ]
        ),
        encoding="utf-8",
    )


def clear_error_log() -> None:
    if ERROR_LOG.exists():
        ERROR_LOG.unlink()


def write_exception_log() -> None:
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    ERROR_LOG.write_text(
        "\n".join(
            [
                f"captured_at={datetime.now(timezone.utc).isoformat()}",
                "runner_exception=true",
                "",
                traceback.format_exc(),
            ]
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())
