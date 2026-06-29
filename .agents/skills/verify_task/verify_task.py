from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from task_state import (
    complete_active_task,
    find_task_entry,
    load_session,
    load_task,
    utc_now,
    validate_scheduler,
    write_session,
)

ROOT = Path(__file__).resolve().parents[3]
FEEDBACK_DIR = ROOT / ".agents" / "feedback"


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
    session = load_session(ROOT)
    validate_scheduler(session)
    selected_id = task_id or session["active_task_id"]
    if selected_id is None:
        raise RuntimeError("No active task to verify")
    _, task_entry = find_task_entry(session, selected_id)
    task = load_task(task_entry, ROOT)

    if selected_id != session["active_task_id"] or task_entry["status"] != "activated":
        raise RuntimeError(
            f"Task {selected_id} is not active. Active task is {session['active_task_id']}."
        )
    if task.get("status") != "activated":
        raise RuntimeError(f"Task file {selected_id} is not activated.")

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

    complete_active_task(session, ROOT)
    write_session(session, ROOT)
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
