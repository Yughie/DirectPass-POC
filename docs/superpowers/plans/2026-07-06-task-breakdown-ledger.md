# Task Breakdown Ledger Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a proposal-first repo task planner so broad code requests become approved WIP=1 ledger tasks instead of one large durable task.

**Architecture:** Add a focused `task_planner` module for proposal records, validation, storage, and ledger approval. Wire it into FastAPI with proposal create/read/approve endpoints, then expose a small proposal review surface in the existing Tasks page.

**Tech Stack:** Python 3.11, FastAPI-compatible direct endpoint functions, JSON-backed local state files, unittest, React/Vite frontend with existing source-string tests.

---

## File Structure

- Create `src/directpass_harness/task_planner.py`: proposal dataclasses, JSON store, validation, planning prompt parsing, and approved ledger writes.
- Modify `src/directpass_harness/__init__.py`: export planner types used by tests and `agent_harness/app.py`.
- Modify `agent_harness/app.py`: instantiate `FileTaskProposalStore`, add proposal API endpoints, and add a small model adapter that turns strict JSON model output into proposals.
- Create `tests/test_task_planner.py`: unit coverage for validation, unsafe paths, collisions, store persistence, and ledger approval.
- Modify `tests/test_state_api.py`: endpoint-level coverage for proposal create/read/approve with fake planner output.
- Modify `frontend/src/App.jsx`: load proposals, render proposal review, create planning proposals, and approve proposals.
- Modify `tests/test_frontend_dashboard.py`: source-level checks for the proposal UI/API path.

## Task 1: Planner Validation And Store

**Files:**
- Create: `src/directpass_harness/task_planner.py`
- Modify: `src/directpass_harness/__init__.py`
- Create: `tests/test_task_planner.py`

- [ ] **Step 1: Write failing tests for proposal validation and storage**

Add `tests/test_task_planner.py`:

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from directpass_harness.task_planner import (
    FileTaskProposalStore,
    ProposalValidationError,
    validate_proposed_tasks,
)


VALID_TASKS = [
    {
        "id": "F24_TASK_PLANNER_CORE",
        "title": "Add Task Planner Core",
        "goal": "Create proposal records and validation.",
        "requirements": ["Validate generated task data."],
        "allowed_paths": ["src/directpass_harness/task_planner.py", "tests/test_task_planner.py"],
        "verification_command": ".\\make.bat test",
        "acceptance_criteria": ["Invalid task proposals are rejected."],
        "notes": ["Generated from a broad planning request."],
    },
    {
        "id": "F25_TASK_PLANNER_API",
        "title": "Add Task Planner API",
        "goal": "Expose proposal review endpoints.",
        "requirements": ["Create, read, and approve proposals."],
        "allowed_paths": ["agent_harness/app.py", "tests/test_state_api.py"],
        "verification_command": ".\\make.bat test",
        "acceptance_criteria": ["Proposal endpoints return public proposal records."],
        "notes": [],
    },
]


class TaskPlannerTest(unittest.TestCase):
    def test_validate_proposed_tasks_accepts_well_formed_tasks(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            (root / ".agents/tasks").mkdir(parents=True)

            validated = validate_proposed_tasks(VALID_TASKS, root)

        self.assertEqual([task["id"] for task in validated], ["F24_TASK_PLANNER_CORE", "F25_TASK_PLANNER_API"])
        self.assertEqual(validated[0]["allowed_paths"][0], "src/directpass_harness/task_planner.py")

    def test_validate_proposed_tasks_rejects_missing_required_fields(self) -> None:
        bad_task = dict(VALID_TASKS[0])
        bad_task.pop("verification_command")

        with TemporaryDirectory() as tempdir:
            with self.assertRaisesRegex(ProposalValidationError, "verification_command"):
                validate_proposed_tasks([bad_task], Path(tempdir))

    def test_validate_proposed_tasks_rejects_unsafe_paths_and_auth_tokens(self) -> None:
        unsafe = dict(VALID_TASKS[0])
        unsafe["allowed_paths"] = ["../outside.py", ".agents/state/auth_tokens.json"]

        with TemporaryDirectory() as tempdir:
            with self.assertRaisesRegex(ProposalValidationError, "outside repository"):
                validate_proposed_tasks([unsafe], Path(tempdir))

    def test_validate_proposed_tasks_rejects_duplicate_and_existing_ids(self) -> None:
        duplicate = [VALID_TASKS[0], VALID_TASKS[0]]
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            (root / ".agents/tasks").mkdir(parents=True)
            with self.assertRaisesRegex(ProposalValidationError, "Duplicate task id"):
                validate_proposed_tasks(duplicate, root)

            (root / ".agents/tasks/F24_TASK_PLANNER_CORE.json").write_text("{}\n", encoding="utf-8")
            with self.assertRaisesRegex(ProposalValidationError, "already exists"):
                validate_proposed_tasks([VALID_TASKS[0]], root)

    def test_file_task_proposal_store_persists_draft_and_failed_proposals(self) -> None:
        with TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "task_proposals.json"
            store = FileTaskProposalStore(path)

            proposal = store.create_proposal(prompt="Build planner", tasks=VALID_TASKS)
            store.mark_failed(proposal.id, "invalid JSON")
            reloaded = FileTaskProposalStore(path).get_proposal(proposal.id)

        self.assertIsNotNone(reloaded)
        assert reloaded is not None
        self.assertEqual(reloaded.status, "failed")
        self.assertEqual(reloaded.error, "invalid JSON")
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn(proposal.id, payload["proposals"])
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_task_planner
```

Expected: FAIL because `directpass_harness.task_planner` does not exist.

- [ ] **Step 3: Implement planner records, validation, and JSON store**

Create `src/directpass_harness/task_planner.py` with this shape:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import secrets
import threading
from typing import Any, Literal, Mapping


ProposalStatus = Literal["draft", "approved", "failed", "rejected"]
REQUIRED_TASK_FIELDS = {
    "id",
    "title",
    "goal",
    "requirements",
    "allowed_paths",
    "verification_command",
    "acceptance_criteria",
    "notes",
}
PROTECTED_PATHS = {".agents/state/auth_tokens.json"}


class ProposalValidationError(ValueError):
    pass


@dataclass(frozen=True)
class TaskProposalRecord:
    id: str
    status: ProposalStatus
    prompt: str
    created_at: str
    updated_at: str
    tasks: tuple[dict[str, Any], ...]
    error: str | None = None
    approved_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "prompt": self.prompt,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "tasks": [dict(task) for task in self.tasks],
            "error": self.error,
            "approved_at": self.approved_at,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TaskProposalRecord":
        tasks = payload.get("tasks", [])
        return cls(
            id=str(payload["id"]),
            status=_coerce_status(payload.get("status")),
            prompt=str(payload["prompt"]),
            created_at=str(payload["created_at"]),
            updated_at=str(payload["updated_at"]),
            tasks=tuple(dict(task) for task in tasks if isinstance(task, dict)),
            error=_optional_str(payload.get("error")),
            approved_at=_optional_str(payload.get("approved_at")),
        )


class FileTaskProposalStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def create_proposal(self, *, prompt: str, tasks: list[Mapping[str, Any]]) -> TaskProposalRecord:
        clean_prompt = prompt.strip()
        if not clean_prompt:
            raise ProposalValidationError("prompt must not be empty")
        now = utc_now()
        proposal = TaskProposalRecord(
            id=f"proposal_{secrets.token_urlsafe(8)}",
            status="draft",
            prompt=clean_prompt,
            created_at=now,
            updated_at=now,
            tasks=tuple(dict(task) for task in tasks),
        )
        with self._lock:
            proposals = self._read_proposals()
            proposals[proposal.id] = proposal
            self._write_proposals(proposals)
        return proposal

    def get_proposal(self, proposal_id: str) -> TaskProposalRecord | None:
        with self._lock:
            return self._read_proposals().get(proposal_id)

    def list_proposals(self, *, limit: int = 50) -> tuple[TaskProposalRecord, ...]:
        with self._lock:
            proposals = sorted(
                self._read_proposals().values(),
                key=lambda proposal: proposal.created_at,
                reverse=True,
            )
        return tuple(proposals[:limit])

    def mark_failed(self, proposal_id: str, error: str) -> TaskProposalRecord:
        return self._replace(proposal_id, status="failed", error=error)

    def mark_approved(self, proposal_id: str) -> TaskProposalRecord:
        now = utc_now()
        return self._replace(proposal_id, status="approved", approved_at=now, error=None)

    def _replace(self, proposal_id: str, **changes: Any) -> TaskProposalRecord:
        with self._lock:
            proposals = self._read_proposals()
            proposal = proposals.get(proposal_id)
            if proposal is None:
                raise KeyError(proposal_id)
            data = proposal.to_dict()
            data.update(changes)
            data["updated_at"] = utc_now()
            proposal = TaskProposalRecord.from_dict(data)
            proposals[proposal_id] = proposal
            self._write_proposals(proposals)
            return proposal

    def _read_proposals(self) -> dict[str, TaskProposalRecord]:
        if not self.path.exists():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        raw = payload.get("proposals", {})
        if not isinstance(raw, dict):
            return {}
        return {
            proposal_id: TaskProposalRecord.from_dict(proposal)
            for proposal_id, proposal in raw.items()
            if isinstance(proposal, dict)
        }

    def _write_proposals(self, proposals: Mapping[str, TaskProposalRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "proposals": {
                proposal_id: proposal.to_dict()
                for proposal_id, proposal in sorted(proposals.items())
            }
        }
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def validate_proposed_tasks(raw_tasks: Any, root: Path) -> list[dict[str, Any]]:
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ProposalValidationError("tasks must be a non-empty list")

    seen: set[str] = set()
    validated: list[dict[str, Any]] = []
    for index, raw_task in enumerate(raw_tasks, start=1):
        if not isinstance(raw_task, dict):
            raise ProposalValidationError(f"task {index} must be an object")
        missing = sorted(REQUIRED_TASK_FIELDS.difference(raw_task))
        if missing:
            raise ProposalValidationError(f"task {index} is missing {', '.join(missing)}")
        task_id = _clean_required_string(raw_task["id"], f"task {index} id")
        if task_id in seen:
            raise ProposalValidationError(f"Duplicate task id: {task_id}")
        if (root / ".agents" / "tasks" / f"{task_id}.json").exists():
            raise ProposalValidationError(f"Task id already exists: {task_id}")
        seen.add(task_id)
        requirements = _clean_string_list(raw_task["requirements"], f"{task_id} requirements")
        allowed_paths = [
            _normalize_allowed_path(path, root)
            for path in _clean_string_list(raw_task["allowed_paths"], f"{task_id} allowed_paths")
        ]
        acceptance = _clean_string_list(raw_task["acceptance_criteria"], f"{task_id} acceptance_criteria")
        notes = _optional_string_list(raw_task["notes"], f"{task_id} notes")
        validated.append(
            {
                "id": task_id,
                "title": _clean_required_string(raw_task["title"], f"{task_id} title"),
                "status": "pending",
                "goal": _clean_required_string(raw_task["goal"], f"{task_id} goal"),
                "requirements": requirements,
                "allowed_paths": allowed_paths,
                "verification_command": _clean_required_string(
                    raw_task["verification_command"],
                    f"{task_id} verification_command",
                ),
                "acceptance_criteria": acceptance,
                "notes": notes,
            }
        )
    return validated


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _coerce_status(value: Any) -> ProposalStatus:
    if value not in {"draft", "approved", "failed", "rejected"}:
        raise ProposalValidationError("unknown proposal status")
    return value


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _clean_required_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProposalValidationError(f"{field_name} must not be empty")
    return value.strip()


def _clean_string_list(value: Any, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise ProposalValidationError(f"{field_name} must be a list")
    cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    if not cleaned:
        raise ProposalValidationError(f"{field_name} must not be empty")
    return cleaned


def _optional_string_list(value: Any, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ProposalValidationError(f"{field_name} must be a list")
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _normalize_allowed_path(path: str, root: Path) -> str:
    normalized = path.replace("\\", "/").strip()
    if normalized in PROTECTED_PATHS:
        raise ProposalValidationError(f"protected path is not allowed: {normalized}")
    posix = PurePosixPath(normalized)
    if posix.is_absolute() or ".." in posix.parts:
        raise ProposalValidationError(f"allowed path points outside repository: {path}")
    resolved = (root / normalized).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ProposalValidationError(f"allowed path points outside repository: {path}") from exc
    return normalized
```

- [ ] **Step 4: Export planner symbols**

Modify `src/directpass_harness/__init__.py`:

```python
from directpass_harness.task_planner import (
    FileTaskProposalStore,
    ProposalValidationError,
    TaskProposalRecord,
    validate_proposed_tasks,
)
```

Add these names to `__all__`:

```python
"FileTaskProposalStore",
"ProposalValidationError",
"TaskProposalRecord",
"validate_proposed_tasks",
```

- [ ] **Step 5: Run planner tests**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_task_planner
```

Expected: PASS.

- [ ] **Step 6: Commit Task 1**

```powershell
git add src/directpass_harness/task_planner.py src/directpass_harness/__init__.py tests/test_task_planner.py
git commit -m "feat: add task proposal planner core"
```

## Task 2: Ledger Approval

**Files:**
- Modify: `src/directpass_harness/task_planner.py`
- Modify: `tests/test_task_planner.py`

- [ ] **Step 1: Write failing approval tests**

Append to `TaskPlannerTest` in `tests/test_task_planner.py`:

```python
    def test_approve_proposal_writes_ledger_and_activates_first_task(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            (root / ".agents/state").mkdir(parents=True)
            (root / ".agents/tasks").mkdir(parents=True)
            (root / ".agents/state/session_map.json").write_text(
                json.dumps({"active_task_id": None, "verified_completion_rate": 1.0, "tasks": []}, indent=2) + "\n",
                encoding="utf-8",
            )
            (root / ".agents/state/active_task.json").write_text(
                json.dumps({"active_task_id": None, "task": None}, indent=2) + "\n",
                encoding="utf-8",
            )
            store = FileTaskProposalStore(root / ".agents/state/task_proposals.json")
            proposal = store.create_proposal(prompt="Build planner", tasks=VALID_TASKS)

            approved = store.approve_proposal(proposal.id, root)

            session = json.loads((root / ".agents/state/session_map.json").read_text(encoding="utf-8"))
            hot = json.loads((root / ".agents/state/active_task.json").read_text(encoding="utf-8"))
            first_task = json.loads((root / ".agents/tasks/F24_TASK_PLANNER_CORE.json").read_text(encoding="utf-8"))
            second_task = json.loads((root / ".agents/tasks/F25_TASK_PLANNER_API.json").read_text(encoding="utf-8"))

        self.assertEqual(approved.status, "approved")
        self.assertEqual(session["active_task_id"], "F24_TASK_PLANNER_CORE")
        self.assertEqual([task["status"] for task in session["tasks"]], ["activated", "pending"])
        self.assertEqual(hot["task"]["id"], "F24_TASK_PLANNER_CORE")
        self.assertEqual(first_task["status"], "activated")
        self.assertEqual(second_task["status"], "pending")
        self.assertIsNone(session["tasks"][0].get("requirements"))
        self.assertEqual(session["tasks"][0]["task_ref"], ".agents/tasks/F24_TASK_PLANNER_CORE.json")

    def test_approve_proposal_fails_when_active_task_exists_without_writing(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            (root / ".agents/state").mkdir(parents=True)
            (root / ".agents/tasks").mkdir(parents=True)
            session = {
                "active_task_id": "EXISTING",
                "verified_completion_rate": 0.0,
                "tasks": [{"id": "EXISTING", "status": "activated", "task_ref": ".agents/tasks/EXISTING.json"}],
            }
            (root / ".agents/state/session_map.json").write_text(json.dumps(session, indent=2) + "\n", encoding="utf-8")
            store = FileTaskProposalStore(root / ".agents/state/task_proposals.json")
            proposal = store.create_proposal(prompt="Build planner", tasks=VALID_TASKS)

            with self.assertRaisesRegex(ProposalValidationError, "active task"):
                store.approve_proposal(proposal.id, root)

            self.assertFalse((root / ".agents/tasks/F24_TASK_PLANNER_CORE.json").exists())
            unchanged = json.loads((root / ".agents/state/session_map.json").read_text(encoding="utf-8"))
            self.assertEqual(unchanged, session)
```

- [ ] **Step 2: Run approval tests to verify failure**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_task_planner.TaskPlannerTest.test_approve_proposal_writes_ledger_and_activates_first_task tests.test_task_planner.TaskPlannerTest.test_approve_proposal_fails_when_active_task_exists_without_writing
```

Expected: FAIL because `approve_proposal` is missing.

- [ ] **Step 3: Implement approval**

Add to `FileTaskProposalStore`:

```python
    def approve_proposal(self, proposal_id: str, root: Path) -> TaskProposalRecord:
        with self._lock:
            proposals = self._read_proposals()
            proposal = proposals.get(proposal_id)
            if proposal is None:
                raise KeyError(proposal_id)
            if proposal.status != "draft":
                raise ProposalValidationError(f"proposal {proposal_id} is not draft")

            session_path = root / ".agents" / "state" / "session_map.json"
            active_path = root / ".agents" / "state" / "active_task.json"
            session = json.loads(session_path.read_text(encoding="utf-8"))
            if session.get("active_task_id") is not None:
                raise ProposalValidationError("cannot approve proposal while an active task exists")

            tasks = validate_proposed_tasks([dict(task) for task in proposal.tasks], root)
            existing_entries = list(session.get("tasks", []))
            generated_entries = []
            for index, task in enumerate(tasks):
                task_status = "activated" if index == 0 else "pending"
                task["status"] = task_status
                task["last_verified_at"] = None
                generated_entries.append(
                    {
                        "id": task["id"],
                        "status": task_status,
                        "task_ref": f".agents/tasks/{task['id']}.json",
                    }
                )

            for task in tasks:
                task_path = root / ".agents" / "tasks" / f"{task['id']}.json"
                task_path.parent.mkdir(parents=True, exist_ok=True)
                task_path.write_text(json.dumps(task, indent=2) + "\n", encoding="utf-8")

            session["tasks"] = [*existing_entries, *generated_entries]
            session["active_task_id"] = tasks[0]["id"]
            session["verified_completion_rate"] = _completion_rate(session)
            session_path.write_text(json.dumps(session, indent=2) + "\n", encoding="utf-8")
            active_path.write_text(
                json.dumps({"active_task_id": tasks[0]["id"], "task": tasks[0]}, indent=2) + "\n",
                encoding="utf-8",
            )

            approved_at = utc_now()
            approved = TaskProposalRecord.from_dict(
                {**proposal.to_dict(), "status": "approved", "updated_at": approved_at, "approved_at": approved_at, "error": None}
            )
            proposals[proposal_id] = approved
            self._write_proposals(proposals)
            return approved
```

Add helper:

```python
def _completion_rate(session: Mapping[str, Any]) -> float:
    tasks = session.get("tasks", [])
    if not isinstance(tasks, list) or not tasks:
        return 0.0
    completed = sum(1 for task in tasks if isinstance(task, dict) and task.get("status") == "completed")
    return round(completed / len(tasks), 4)
```

- [ ] **Step 4: Run planner tests**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_task_planner
```

Expected: PASS.

- [ ] **Step 5: Commit Task 2**

```powershell
git add src/directpass_harness/task_planner.py tests/test_task_planner.py
git commit -m "feat: approve task proposals into ledger"
```

## Task 3: Proposal API

**Files:**
- Modify: `agent_harness/app.py`
- Modify: `tests/test_state_api.py`

- [ ] **Step 1: Write failing API tests**

Add imports in `tests/test_state_api.py`:

```python
from directpass_harness import FileTaskProposalStore
```

Append tests to `StateApiTest`:

```python
    def test_task_proposal_apis_create_read_and_approve(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            (root / ".agents/state").mkdir(parents=True)
            (root / ".agents/tasks").mkdir(parents=True)
            (root / ".agents/state/session_map.json").write_text(
                json.dumps({"active_task_id": None, "verified_completion_rate": 1.0, "tasks": []}, indent=2) + "\n",
                encoding="utf-8",
            )
            (root / ".agents/state/active_task.json").write_text(
                json.dumps({"active_task_id": None, "task": None}, indent=2) + "\n",
                encoding="utf-8",
            )
            original_root = app_module.ROOT
            original_store = app_module.task_proposal_store
            original_generator = app_module.task_proposal_generator
            app_module.ROOT = root
            app_module.task_proposal_store = FileTaskProposalStore(root / ".agents/state/task_proposals.json")
            app_module.task_proposal_generator = lambda prompt: [
                {
                    "id": "F24_TASK_PLANNER_API",
                    "title": "Add Planner API",
                    "goal": "Expose planner endpoints.",
                    "requirements": ["Create task proposal endpoints."],
                    "allowed_paths": ["agent_harness/app.py", "tests/test_state_api.py"],
                    "verification_command": ".\\make.bat test",
                    "acceptance_criteria": ["API can approve a proposal."],
                    "notes": [],
                }
            ]
            self.addCleanup(setattr, app_module, "ROOT", original_root)
            self.addCleanup(setattr, app_module, "task_proposal_store", original_store)
            self.addCleanup(setattr, app_module, "task_proposal_generator", original_generator)

            created = app_module.api_create_task_proposal(
                {"prompt": "Build a planner", "planning_mode": "repo_ledger"}
            )
            listed = app_module.api_list_task_proposals()
            detail = app_module.api_get_task_proposal(created["id"])
            approved = app_module.api_approve_task_proposal(created["id"])

        self.assertEqual(created["status"], "draft")
        self.assertEqual(listed["proposals"][0]["id"], created["id"])
        self.assertEqual(detail["tasks"][0]["id"], "F24_TASK_PLANNER_API")
        self.assertEqual(approved["status"], "approved")
        self.assertTrue((root / ".agents/tasks/F24_TASK_PLANNER_API.json").exists())

    def test_task_proposal_create_rejects_non_repo_ledger_mode(self) -> None:
        response = app_module.api_create_task_proposal({"prompt": "Build a planner"})

        self.assertEqual(response["error"], "planning_mode must be repo_ledger")
```

- [ ] **Step 2: Run API tests to verify failure**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_state_api.StateApiTest.test_task_proposal_apis_create_read_and_approve tests.test_state_api.StateApiTest.test_task_proposal_create_rejects_non_repo_ledger_mode
```

Expected: FAIL because `api_create_task_proposal`, `api_list_task_proposals`, and globals are missing.

- [ ] **Step 3: Add app imports and globals**

Modify the import from `directpass_harness` in `agent_harness/app.py`:

```python
    FileTaskProposalStore,
    ProposalValidationError,
    TaskProposalRecord,
    validate_proposed_tasks,
```

Add constants/globals near `TASK_STORE`:

```python
TASK_PROPOSAL_STORE = ROOT / ".agents" / "state" / "task_proposals.json"
```

```python
task_proposal_store = FileTaskProposalStore(TASK_PROPOSAL_STORE)
```

- [ ] **Step 4: Add proposal generator and public serializer**

Add in `agent_harness/app.py`:

```python
TASK_PLANNING_INSTRUCTIONS = (
    "You are DirectPass Planner. Return only strict JSON with a top-level tasks array. "
    "Each task must include id, title, goal, requirements, allowed_paths, "
    "verification_command, acceptance_criteria, and notes. Tasks must be small, "
    "ordered, and compatible with WIP=1 repository execution."
)


def task_proposal_record_to_public_dict(proposal: TaskProposalRecord) -> dict[str, Any]:
    return proposal.to_dict()


def generate_task_proposal_tasks(prompt: str) -> list[dict[str, Any]]:
    payload = {
        "model": "gpt-5.5",
        "instructions": TASK_PLANNING_INSTRUCTIONS,
        "input": [user_input_item(prompt)],
        "stream": False,
        "store": False,
    }
    events = list(chat_network_client.stream_user_request(
        subject=DEFAULT_CHAT_SUBJECT,
        account_id=None,
        payload=payload,
    ))
    text = "".join(event.data for event in events).strip()
    parsed = json.loads(text)
    tasks = parsed.get("tasks") if isinstance(parsed, dict) else None
    if not isinstance(tasks, list):
        raise ProposalValidationError("planner response must include tasks")
    return tasks


task_proposal_generator = generate_task_proposal_tasks
```

Note: tests use `task_proposal_generator` as a fake. If the real connector returns a completed response instead of raw JSON event data, a later refinement can reuse existing completed-response text extraction. This first API task only needs a seam and endpoint behavior.

- [ ] **Step 5: Add proposal endpoints**

Add to `agent_harness/app.py`:

```python
@app.post("/api/task-proposals")
def api_create_task_proposal(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("planning_mode") != "repo_ledger":
        return {"error": "planning_mode must be repo_ledger"}
    prompt = payload.get("prompt") or payload.get("message") or ""
    if not isinstance(prompt, str) or not prompt.strip():
        return {"error": "prompt must not be empty"}
    try:
        tasks = validate_proposed_tasks(task_proposal_generator(prompt), ROOT)
        proposal = task_proposal_store.create_proposal(prompt=prompt, tasks=tasks)
    except (ProposalValidationError, json.JSONDecodeError, ValueError) as exc:
        return {"error": str(exc)}
    return task_proposal_record_to_public_dict(proposal)


@app.get("/api/task-proposals")
def api_list_task_proposals(limit: int = 50) -> dict[str, Any]:
    return {
        "proposals": [
            task_proposal_record_to_public_dict(proposal)
            for proposal in task_proposal_store.list_proposals(limit=limit)
        ]
    }


@app.get("/api/task-proposals/{proposal_id}")
def api_get_task_proposal(proposal_id: str) -> dict[str, Any]:
    proposal = task_proposal_store.get_proposal(proposal_id)
    if proposal is None:
        return {"error": "proposal not found", "proposal_id": proposal_id}
    return task_proposal_record_to_public_dict(proposal)


@app.post("/api/task-proposals/{proposal_id}/approve")
def api_approve_task_proposal(proposal_id: str) -> dict[str, Any]:
    try:
        proposal = task_proposal_store.approve_proposal(proposal_id, ROOT)
    except KeyError:
        return {"error": "proposal not found", "proposal_id": proposal_id}
    except ProposalValidationError as exc:
        return {"error": str(exc), "proposal_id": proposal_id}
    return task_proposal_record_to_public_dict(proposal)
```

- [ ] **Step 6: Run API tests**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_state_api.StateApiTest.test_task_proposal_apis_create_read_and_approve tests.test_state_api.StateApiTest.test_task_proposal_create_rejects_non_repo_ledger_mode
```

Expected: PASS.

- [ ] **Step 7: Commit Task 3**

```powershell
git add agent_harness/app.py tests/test_state_api.py
git commit -m "feat: add task proposal APIs"
```

## Task 4: Frontend Proposal Review

**Files:**
- Modify: `frontend/src/App.jsx`
- Modify: `tests/test_frontend_dashboard.py`

- [ ] **Step 1: Write failing frontend source test**

Append to `tests/test_frontend_dashboard.py`:

```python
    def test_task_dashboard_defines_task_proposal_review_controls(self) -> None:
        app_source = (FRONTEND / "src" / "App.jsx").read_text(encoding="utf-8")

        self.assertIn("taskProposals", app_source)
        self.assertIn("loadTaskProposals", app_source)
        self.assertIn("handleCreateTaskProposal", app_source)
        self.assertIn("handleApproveTaskProposal", app_source)
        self.assertIn("Repo task proposal", app_source)
        self.assertIn("Approve proposal", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/task-proposals`", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/task-proposals/${proposalId}/approve`", app_source)
        self.assertIn('planning_mode: "repo_ledger"', app_source)
```

- [ ] **Step 2: Run frontend test to verify failure**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_frontend_dashboard.FrontendDashboardTest.test_task_dashboard_defines_task_proposal_review_controls
```

Expected: FAIL because proposal UI strings are missing.

- [ ] **Step 3: Add proposal state and loading**

Modify top-level `App` state near task state:

```jsx
  const [taskProposals, setTaskProposals] = useState([]);
  const [proposalStatus, setProposalStatus] = useState("idle");
```

Modify the Tasks page effect:

```jsx
    loadTasks(cancelled);
    loadTaskProposals(cancelled);
    const timer = window.setInterval(() => {
      loadTasks(cancelled);
      loadTaskProposals(cancelled);
    }, 1500);
```

Add helpers near `loadTasks`:

```jsx
  async function loadTaskProposals(cancelled = false) {
    try {
      const response = await fetch(`${apiOrigin}/api/task-proposals`);
      if (!response.ok) {
        throw new Error(`proposal list failed: ${response.status}`);
      }
      const payload = await response.json();
      if (cancelled) {
        return;
      }
      setTaskProposals(Array.isArray(payload.proposals) ? payload.proposals : []);
    } catch (error) {
      if (!cancelled) {
        setTaskProposals([]);
      }
    }
  }
```

- [ ] **Step 4: Add create and approve handlers**

Add near task handlers:

```jsx
  async function handleCreateTaskProposal(event) {
    event.preventDefault();
    const prompt = taskPrompt.trim();
    if (!prompt) {
      return;
    }
    setProposalStatus("creating");
    const response = await fetch(`${apiOrigin}/api/task-proposals`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt,
        planning_mode: "repo_ledger",
      }),
    });
    const payload = await response.json();
    setProposalStatus(payload.error ? "error" : "idle");
    await loadTaskProposals(false);
  }

  async function handleApproveTaskProposal(proposalId) {
    setProposalStatus("approving");
    await fetch(`${apiOrigin}/api/task-proposals/${proposalId}/approve`, { method: "POST" });
    setProposalStatus("idle");
    await loadTaskProposals(false);
    await loadTasks(false);
  }
```

- [ ] **Step 5: Pass proposal props into `TaskDashboardPage`**

Update the call:

```jsx
          <TaskDashboardPage
            mode={taskMode}
            onApproveTaskProposal={handleApproveTaskProposal}
            onCancelTask={handleCancelTask}
            onCreateTaskProposal={handleCreateTaskProposal}
            onModeChange={setTaskMode}
            onPromptChange={setTaskPrompt}
            onSelectTask={setSelectedTaskId}
            onSubmit={handleCreateTask}
            prompt={taskPrompt}
            proposalStatus={proposalStatus}
            selectedTaskId={selectedTaskId}
            status={taskStatus}
            taskProposals={taskProposals}
            tasks={tasks}
          />
```

Update the component signature with:

```jsx
  onApproveTaskProposal,
  onCreateTaskProposal,
  proposalStatus,
  taskProposals,
```

- [ ] **Step 6: Render proposal review controls**

Inside `TaskDashboardPage`, add a second form button next to “Start task”:

```jsx
          <button
            className={secondaryButton}
            type="button"
            onClick={onCreateTaskProposal}
            disabled={!prompt.trim() || proposalStatus === "creating"}
          >
            Propose repo tasks
          </button>
```

If the existing form submit structure makes `type="button"` awkward, use this exact wrapper:

```jsx
        <div className="flex flex-wrap gap-2">
          <button className={primaryButton} type="submit" disabled={!prompt.trim() || status === "creating"}>
            Start task
          </button>
          <button
            className={secondaryButton}
            type="button"
            onClick={onCreateTaskProposal}
            disabled={!prompt.trim() || proposalStatus === "creating"}
          >
            Propose repo tasks
          </button>
        </div>
```

Add a proposal list panel in `TaskDashboardPage`:

```jsx
      <section className={`${panelClass} min-h-0 overflow-y-auto p-4`} aria-label="Repo task proposal">
        <PanelHeading eyebrow="Repo task proposal" title="Pending breakdowns" />
        <div className="mt-4 space-y-3">
          {taskProposals.length ? (
            taskProposals.map((proposal) => (
              <article key={proposal.id} className="rounded border border-slate-200 p-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-sm font-black text-slate-950">{proposal.prompt}</p>
                    <p className="text-xs font-bold uppercase text-slate-500">{proposal.status}</p>
                  </div>
                  {proposal.status === "draft" ? (
                    <button
                      className={secondaryButton}
                      type="button"
                      onClick={() => onApproveTaskProposal(proposal.id)}
                    >
                      Approve proposal
                    </button>
                  ) : null}
                </div>
                <ol className="mt-3 space-y-2">
                  {(proposal.tasks || []).map((task) => (
                    <li key={task.id} className="text-sm text-slate-700">
                      <span className="font-black text-slate-950">{task.id}</span> {task.title}
                    </li>
                  ))}
                </ol>
              </article>
            ))
          ) : (
            <p className="text-sm font-semibold text-slate-500">No repo task proposals yet.</p>
          )}
        </div>
      </section>
```

- [ ] **Step 7: Run frontend test**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_frontend_dashboard.FrontendDashboardTest.test_task_dashboard_defines_task_proposal_review_controls
```

Expected: PASS.

- [ ] **Step 8: Commit Task 4**

```powershell
git add frontend/src/App.jsx tests/test_frontend_dashboard.py
git commit -m "feat: show task proposals in dashboard"
```

## Task 5: Final Integration And Verification

**Files:**
- Modify only if tests reveal a missed export or endpoint helper: `agent_harness/app.py`, `src/directpass_harness/task_planner.py`, `frontend/src/App.jsx`
- Test: full suite

- [ ] **Step 1: Run targeted suites**

Run:

```powershell
$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_task_planner tests.test_state_api tests.test_frontend_dashboard
```

Expected: PASS.

- [ ] **Step 2: Run full verification**

Run:

```powershell
.\make.bat test
```

Expected: exit code 0.

- [ ] **Step 3: Commit final integration fixes**

If final integration changed files:

```powershell
git add agent_harness/app.py tests/test_state_api.py
git commit -m "test: cover task proposal listing"
```

- [ ] **Step 4: Record manual acceptance checks**

Confirm these facts from the test outputs and local files:

```text
- Proposal creation stores draft proposals without touching session_map.json.
- Proposal approval refuses to run when active_task_id is not null.
- Proposal approval writes .agents/tasks/*.json only after approval.
- Only the first approved task is activated.
- active_task.json mirrors the activated task.
- .\make.bat test exits 0.
```
