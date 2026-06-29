from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
SESSION_MAP = ROOT / ".agents" / "state" / "session_map.json"
ACTIVE_TASK = ROOT / ".agents" / "state" / "active_task.json"
AUTH_TOKENS = ".agents/state/auth_tokens.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def load_session(root: Path = ROOT) -> dict[str, Any]:
    return load_json(root / ".agents" / "state" / "session_map.json")


def write_session(session: dict[str, Any], root: Path = ROOT) -> None:
    write_json(root / ".agents" / "state" / "session_map.json", session)


def task_path(task_entry: dict[str, Any], root: Path = ROOT) -> Path:
    task_ref = task_entry.get("task_ref")
    if not isinstance(task_ref, str) or not task_ref:
        raise ValueError(f"Task {task_entry.get('id')} is missing task_ref")
    return root / task_ref


def load_task(task_entry: dict[str, Any], root: Path = ROOT) -> dict[str, Any]:
    return load_json(task_path(task_entry, root))


def write_task(task_entry: dict[str, Any], task: dict[str, Any], root: Path = ROOT) -> None:
    write_json(task_path(task_entry, root), task)


def find_task_entry(session: dict[str, Any], task_id: str) -> tuple[int, dict[str, Any]]:
    matches = [
        (index, task)
        for index, task in enumerate(session.get("tasks", []))
        if task.get("id") == task_id
    ]
    if not matches:
        raise ValueError(f"Unknown task id: {task_id}")
    if len(matches) > 1:
        raise ValueError(f"Task id is not unique: {task_id}")
    return matches[0]


def active_task_entry(session: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
    active_task_id = session.get("active_task_id")
    if active_task_id is None:
        return None
    if not isinstance(active_task_id, str):
        raise ValueError("active_task_id must be a string or null")
    return find_task_entry(session, active_task_id)


def completion_rate(session: dict[str, Any]) -> float:
    tasks = session.get("tasks", [])
    if not tasks:
        return 0.0
    completed = sum(1 for task in tasks if task.get("status") == "completed")
    return round(completed / len(tasks), 4)


def validate_scheduler(session: dict[str, Any]) -> None:
    seen: set[str] = set()
    activated = []
    for task in session.get("tasks", []):
        task_id = task.get("id")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("Every scheduler task must have an id")
        if task_id in seen:
            raise ValueError(f"Duplicate scheduler task id: {task_id}")
        seen.add(task_id)
        if "requirements" in task or "verification_command" in task or "title" in task:
            raise ValueError("Scheduler tasks must stay compact; move details to task_ref")
        if not isinstance(task.get("task_ref"), str):
            raise ValueError(f"Task {task_id} is missing task_ref")
        if task.get("status") == "activated":
            activated.append(task_id)

    active_task_id = session.get("active_task_id")
    if active_task_id is None:
        if activated:
            raise ValueError("No active_task_id is set, but an activated task exists")
        return
    if activated != [active_task_id]:
        raise ValueError("Exactly one task must be activated and match active_task_id")


def validate_completed_session(session: dict[str, Any]) -> None:
    incomplete = [
        task.get("id")
        for task in session.get("tasks", [])
        if task.get("status") != "completed"
    ]
    if incomplete:
        raise RuntimeError(f"No active task, but incomplete tasks remain: {incomplete}")


def regenerate_active_task(session: dict[str, Any], root: Path = ROOT) -> dict[str, Any]:
    active = active_task_entry(session)
    payload: dict[str, Any]
    if active is None:
        payload = {"active_task_id": None, "task": None}
    else:
        _, entry = active
        payload = {"active_task_id": entry["id"], "task": load_task(entry, root)}
    write_json(root / ".agents" / "state" / "active_task.json", payload)
    return payload


def complete_active_task(session: dict[str, Any], root: Path = ROOT) -> dict[str, Any]:
    active = active_task_entry(session)
    if active is None:
        raise RuntimeError("No active task to complete")
    active_index, active_entry = active
    if active_entry.get("status") != "activated":
        raise RuntimeError(f"Active task {active_entry.get('id')} is not activated")

    task = load_task(active_entry, root)
    if task.get("status") != "activated":
        raise RuntimeError(f"Active task file {active_entry.get('id')} is not activated")

    verified_at = utc_now()
    active_entry["status"] = "completed"
    active_entry["last_verified_at"] = verified_at
    task["status"] = "completed"
    task["last_verified_at"] = verified_at
    write_task(active_entry, task, root)

    next_entry = None
    for candidate in session.get("tasks", [])[active_index + 1 :]:
        if candidate.get("status") == "pending":
            next_entry = candidate
            break

    if next_entry is None:
        session["active_task_id"] = None
    else:
        next_entry["status"] = "activated"
        session["active_task_id"] = next_entry["id"]
        next_task = load_task(next_entry, root)
        next_task["status"] = "activated"
        write_task(next_entry, next_task, root)

    session["verified_completion_rate"] = completion_rate(session)
    regenerate_active_task(session, root)
    return task


def active_verification_command(session: dict[str, Any], root: Path = ROOT) -> str:
    active = active_task_entry(session)
    if active is None:
        return test_command()
    _, entry = active
    command = load_task(entry, root).get("verification_command")
    if not isinstance(command, str) or not command:
        raise ValueError(f"Active task {entry.get('id')} is missing verification_command")
    return command


def task_checkpoint_paths(
    session: dict[str, Any],
    root: Path = ROOT,
    *,
    include_state: bool = True,
) -> list[str]:
    active = active_task_entry(session)
    paths: list[str] = []
    if active is not None:
        _, entry = active
        task = load_task(entry, root)
        allowed_paths = task.get("allowed_paths", [])
        if not isinstance(allowed_paths, list):
            raise ValueError(f"Task {entry.get('id')} allowed_paths must be a list")
        paths.extend(str(path) for path in allowed_paths)
        paths.append(str(entry["task_ref"]))

    if include_state:
        paths.extend(
            [
                ".agents/state/session_map.json",
                ".agents/state/active_task.json",
            ]
        )

    clean_paths = []
    for path in paths:
        normalized = path.replace("\\", "/").strip()
        if not normalized or normalized == "." or normalized == AUTH_TOKENS:
            continue
        if normalized not in clean_paths:
            clean_paths.append(normalized)
    return clean_paths


def checkpoint_paths(session: dict[str, Any], root: Path = ROOT) -> list[str]:
    configured = os.environ.get("CHECKPOINT_PATHS")
    if configured:
        return [path for path in configured.split(os.pathsep) if path]
    if os.environ.get("DIRECTPASS_CHECKPOINT_ALL") == "1":
        return ["."]
    return task_checkpoint_paths(session, root)


def test_command() -> str:
    if os.name == "nt":
        return r".\make.bat test"
    return "make test"
