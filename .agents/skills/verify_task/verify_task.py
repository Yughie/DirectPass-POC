from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
SESSION_MAP = ROOT / ".agents" / "state" / "session_map.json"
FEEDBACK_DIR = ROOT / ".agents" / "feedback"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_session() -> dict[str, Any]:
    return json.loads(SESSION_MAP.read_text(encoding="utf-8"))


def save_session(session: dict[str, Any]) -> None:
    SESSION_MAP.write_text(json.dumps(session, indent=2) + "\n", encoding="utf-8")


def find_task(session: dict[str, Any], task_id: str) -> dict[str, Any]:
    for task in session["tasks"]:
        if task["id"] == task_id:
            return task
    raise ValueError(f"Unknown task id: {task_id}")


def completion_rate(session: dict[str, Any]) -> float:
    tasks = session["tasks"]
    if not tasks:
        return 0.0
    completed = sum(1 for task in tasks if task["status"] == "completed")
    return round(completed / len(tasks), 4)


def activate_next_pending(session: dict[str, Any]) -> None:
    for task in session["tasks"]:
        if task["status"] == "pending":
            task["status"] = "activated"
            session["active_task_id"] = task["id"]
            return
    session["active_task_id"] = None


def write_failure(task: dict[str, Any], result: subprocess.CompletedProcess[str]) -> Path:
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = utc_now().replace(":", "").replace("+", "Z")
    json_path = FEEDBACK_DIR / f"{task['id']}_failure_{timestamp}.json"
    log_path = FEEDBACK_DIR / "latest_failure.log"
    payload = {
        "task_id": task["id"],
        "title": task["title"],
        "verification_command": task["verification_command"],
        "exit_code": result.returncode,
        "captured_at": utc_now(),
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    log_path.write_text(
        "\n".join(
            [
                f"task_id={task['id']}",
                f"command={task['verification_command']}",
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
    return json_path


def verify(task_id: str | None) -> int:
    session = load_session()
    selected_id = task_id or session["active_task_id"]
    task = find_task(session, selected_id)

    if selected_id != session["active_task_id"] or task["status"] != "activated":
        raise RuntimeError(
            f"Task {selected_id} is not active. Active task is {session['active_task_id']}."
        )

    result = subprocess.run(
        task["verification_command"],
        cwd=ROOT,
        shell=True,
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "PYTHON": sys.executable},
    )

    if result.returncode != 0:
        failure_path = write_failure(task, result)
        print(f"Verification failed. Telemetry written to {failure_path}", file=sys.stderr)
        return result.returncode

    task["status"] = "completed"
    task["last_verified_at"] = utc_now()
    activate_next_pending(session)
    session["verified_completion_rate"] = completion_rate(session)
    save_session(session)
    print(f"Verified {task['id']}: {task['title']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the active session-map task.")
    parser.add_argument("task_id", nargs="?", help="Task id to verify. Defaults to active_task_id.")
    args = parser.parse_args()

    try:
        return verify(args.task_id)
    except Exception as exc:
        print(f"verify_task error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
