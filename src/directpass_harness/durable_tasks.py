from __future__ import annotations

from collections.abc import Iterable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import threading
from typing import Any, Literal, Protocol

from directpass_harness.response_connector import SseEvent


TaskMode = Literal["research", "code"]
TaskStatus = Literal[
    "queued",
    "running",
    "waiting_for_approval",
    "completed",
    "failed",
    "cancelled",
]
TERMINAL_STATUSES: frozenset[TaskStatus] = frozenset({"completed", "failed", "cancelled"})


@dataclass(frozen=True)
class TaskEvent:
    id: str
    task_id: str
    type: str
    message: str
    created_at: str
    data: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "type": self.type,
            "message": self.message,
            "created_at": self.created_at,
            "data": dict(self.data),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TaskEvent":
        data = payload.get("data", {})
        return cls(
            id=str(payload["id"]),
            task_id=str(payload["task_id"]),
            type=str(payload["type"]),
            message=str(payload["message"]),
            created_at=str(payload["created_at"]),
            data=data if isinstance(data, dict) else {},
        )


@dataclass(frozen=True)
class TaskRecord:
    id: str
    mode: TaskMode
    prompt: str
    status: TaskStatus
    created_at: str
    updated_at: str
    context: Mapping[str, Any] = field(default_factory=dict)
    events: tuple[TaskEvent, ...] = ()
    final_answer: str | None = None
    error: str | None = None
    previous_response_id: str | None = None
    conversation_id: str | None = None
    cancel_requested: bool = False
    attempt_count: int = 0
    max_attempts: int = 2
    started_at: str | None = None
    completed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "mode": self.mode,
            "prompt": self.prompt,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "context": dict(self.context),
            "events": [event.to_dict() for event in self.events],
            "final_answer": self.final_answer,
            "error": self.error,
            "previous_response_id": self.previous_response_id,
            "conversation_id": self.conversation_id,
            "cancel_requested": self.cancel_requested,
            "attempt_count": self.attempt_count,
            "max_attempts": self.max_attempts,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TaskRecord":
        context = payload.get("context", {})
        return cls(
            id=str(payload["id"]),
            mode=_coerce_mode(payload.get("mode")),
            prompt=str(payload["prompt"]),
            status=_coerce_status(payload.get("status")),
            created_at=str(payload["created_at"]),
            updated_at=str(payload["updated_at"]),
            context=context if isinstance(context, dict) else {},
            events=tuple(
                TaskEvent.from_dict(event)
                for event in payload.get("events", [])
                if isinstance(event, dict)
            ),
            final_answer=_optional_str(payload.get("final_answer")),
            error=_optional_str(payload.get("error")),
            previous_response_id=_optional_str(payload.get("previous_response_id")),
            conversation_id=_optional_str(payload.get("conversation_id")),
            cancel_requested=bool(payload.get("cancel_requested", False)),
            attempt_count=_optional_int(payload.get("attempt_count"), default=0),
            max_attempts=max(1, _optional_int(payload.get("max_attempts"), default=2)),
            started_at=_optional_str(payload.get("started_at")),
            completed_at=_optional_str(payload.get("completed_at")),
        )


@dataclass(frozen=True)
class ToolApprovalRequest:
    id: str
    task_id: str
    tool_name: str
    arguments: Mapping[str, Any]
    reason: str


@dataclass(frozen=True)
class ToolExecutionResult:
    approval_id: str
    tool_name: str
    ok: bool
    content: str
    error: str | None = None


class TaskStore(Protocol):
    def create_task(
        self,
        *,
        mode: TaskMode,
        prompt: str,
        context: Mapping[str, Any] | None = None,
    ) -> TaskRecord:
        """Persist a queued task."""

    def list_tasks(self, *, limit: int = 50) -> tuple[TaskRecord, ...]:
        """Return recent tasks."""

    def get_task(self, task_id: str) -> TaskRecord | None:
        """Return one task if it exists."""

    def update_task(self, task_id: str, **changes: Any) -> TaskRecord:
        """Apply task-level changes."""

    def append_event(
        self,
        task_id: str,
        *,
        event_type: str,
        message: str,
        data: Mapping[str, Any] | None = None,
    ) -> TaskRecord:
        """Append an event and refresh updated_at."""

    def delete_task(self, task_id: str) -> TaskRecord | None:
        """Delete a terminal task and return it if found."""


class ModelProvider(Protocol):
    def stream_task(self, task: TaskRecord) -> Iterable[SseEvent]:
        """Stream model events for a durable task."""


class FileTaskStore:
    """Small JSON-backed task ledger for local durable task runs."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def create_task(
        self,
        *,
        mode: TaskMode,
        prompt: str,
        context: Mapping[str, Any] | None = None,
    ) -> TaskRecord:
        clean_prompt = prompt.strip()
        if not clean_prompt:
            raise ValueError("prompt must not be empty")
        task = TaskRecord(
            id=f"task_{secrets.token_urlsafe(8)}",
            mode=_coerce_mode(mode),
            prompt=clean_prompt,
            status="queued",
            created_at=utc_now(),
            updated_at=utc_now(),
            context=dict(context or {}),
        )
        with self._lock:
            tasks = self._read_tasks()
            tasks[task.id] = task
            self._write_tasks(tasks)
        return task

    def list_tasks(self, *, limit: int = 50) -> tuple[TaskRecord, ...]:
        with self._lock:
            tasks = sorted(
                self._read_tasks().values(),
                key=lambda task: task.created_at,
                reverse=True,
            )
        return tuple(tasks[:limit])

    def get_task(self, task_id: str) -> TaskRecord | None:
        with self._lock:
            return self._read_tasks().get(task_id)

    def update_task(self, task_id: str, **changes: Any) -> TaskRecord:
        with self._lock:
            tasks = self._read_tasks()
            task = tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            task = _replace_task(task, updated_at=utc_now(), **changes)
            tasks[task_id] = task
            self._write_tasks(tasks)
            return task

    def append_event(
        self,
        task_id: str,
        *,
        event_type: str,
        message: str,
        data: Mapping[str, Any] | None = None,
    ) -> TaskRecord:
        with self._lock:
            tasks = self._read_tasks()
            task = tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            event = TaskEvent(
                id=f"evt_{secrets.token_urlsafe(8)}",
                task_id=task_id,
                type=event_type,
                message=message,
                created_at=utc_now(),
                data=dict(data or {}),
            )
            task = _replace_task(
                task,
                events=(*task.events, event),
                updated_at=event.created_at,
            )
            tasks[task_id] = task
            self._write_tasks(tasks)
            return task

    def delete_task(self, task_id: str) -> TaskRecord | None:
        with self._lock:
            tasks = self._read_tasks()
            task = tasks.get(task_id)
            if task is None:
                return None
            if task.status not in TERMINAL_STATUSES:
                raise ValueError(task_id)
            del tasks[task_id]
            self._write_tasks(tasks)
            return task

    def request_cancel(self, task_id: str) -> TaskRecord:
        task = self.get_task(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.status in TERMINAL_STATUSES:
            return task
        updated = self.update_task(task_id, cancel_requested=True, status="cancelled")
        return self.append_event(
            task_id,
            event_type="task.cancelled",
            message="Cancellation requested.",
            data={"status": updated.status},
        )

    def recover_interrupted_tasks(self) -> tuple[TaskRecord, ...]:
        recovered: list[TaskRecord] = []
        with self._lock:
            tasks = self._read_tasks()
            ordered_tasks = sorted(tasks.items(), key=lambda item: item[1].created_at)
            for task_id, task in ordered_tasks:
                if task.status == "queued":
                    recovered.append(task)
                    continue
                if task.status == "running":
                    event = TaskEvent(
                        id=f"evt_{secrets.token_urlsafe(8)}",
                        task_id=task_id,
                        type="task.recovered",
                        message="Task recovered after interrupted worker run.",
                        created_at=utc_now(),
                        data={"previous_status": "running", "status": "queued"},
                    )
                    task = _replace_task(
                        task,
                        status="queued",
                        events=(*task.events, event),
                        updated_at=event.created_at,
                    )
                    tasks[task_id] = task
                    recovered.append(task)
            self._write_tasks(tasks)
        return tuple(recovered)

    def retry_failed_task(self, task_id: str) -> TaskRecord:
        task = self.get_task(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.status != "failed":
            raise ValueError(task_id)
        updated = self.update_task(
            task_id,
            status="queued",
            error=None,
            completed_at=None,
            cancel_requested=False,
        )
        return self.append_event(
            task_id,
            event_type="task.retry_requested",
            message="Manual retry requested.",
            data={
                "attempt_count": updated.attempt_count,
                "max_attempts": updated.max_attempts,
            },
        )

    def _read_tasks(self) -> dict[str, TaskRecord]:
        if not self.path.exists():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        raw_tasks = payload.get("tasks", {})
        if not isinstance(raw_tasks, dict):
            return {}
        return {
            task_id: TaskRecord.from_dict(raw_task)
            for task_id, raw_task in raw_tasks.items()
            if isinstance(raw_task, dict)
        }

    def _write_tasks(self, tasks: Mapping[str, TaskRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "tasks": {
                task_id: task.to_dict()
                for task_id, task in sorted(tasks.items(), key=lambda item: item[0])
            }
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


class DurableTaskWorker:
    """Runs durable tasks in one background lane."""

    def __init__(self, *, store: FileTaskStore, provider: ModelProvider, artifact_dir: str | Path | None = None) -> None:
        self.store = store
        self.provider = provider
        self.artifact_dir = Path(artifact_dir) if artifact_dir is not None else None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="directpass-task")
        self._futures: dict[str, Future[None]] = {}
        self._lock = threading.Lock()

    def submit(self, task_id: str) -> None:
        with self._lock:
            if task_id in self._futures:
                return
            self._futures[task_id] = self._executor.submit(self._run_task, task_id)

    def _run_task(self, task_id: str) -> None:
        try:
            while True:
                task = self.store.get_task(task_id)
                if task is None or task.status in TERMINAL_STATUSES:
                    return
                started_at = utc_now()
                task = self.store.update_task(
                    task_id,
                    status="running",
                    attempt_count=task.attempt_count + 1,
                    started_at=started_at,
                    completed_at=None,
                    error=None,
                )
                self.store.append_event(
                    task_id,
                    event_type="task.started",
                    message=f"{task.mode.title()} task started.",
                    data={
                        "mode": task.mode,
                        "attempt_count": task.attempt_count,
                        "max_attempts": task.max_attempts,
                    },
                )
                try:
                    answer_parts: list[str] = []
                    completed_answer: str | None = None
                    latest_response_id: str | None = None
                    output_started = False
                    observed_events: list[dict[str, Any]] = []
                    for event in self.provider.stream_task(task):
                        current = self.store.get_task(task_id)
                        if current is None or current.cancel_requested or current.status == "cancelled":
                            self.store.update_task(
                                task_id,
                                status="cancelled",
                                cancel_requested=True,
                                completed_at=utc_now(),
                            )
                            self.store.append_event(
                                task_id,
                                event_type="task.cancelled",
                                message="Task stopped before completion.",
                            )
                            return
                        payload = _json_payload(event)
                        observed_events.append(
                            {
                                "event": event.event,
                                "type": payload.get("type"),
                                "keys": sorted(str(key) for key in payload.keys()),
                            }
                        )
                        observed_events = observed_events[-10:]
                        delta = _extract_delta(event, payload)
                        if delta:
                            answer_parts.append(delta)
                            if not output_started:
                                output_started = True
                                self.store.append_event(
                                    task_id,
                                    event_type="model.streaming",
                                    message="Model output started.",
                                    data={"event": event.event},
                                )
                        else:
                            completed_answer = _extract_done_output_text(event, payload) or completed_answer
                        response_id = _extract_response_id(payload)
                        if response_id and response_id != latest_response_id:
                            latest_response_id = response_id
                            completed_text = _extract_completed_output_text(payload)
                            if completed_text:
                                completed_answer = completed_text
                            self.store.append_event(
                                task_id,
                                event_type="model.completed",
                                message="Model response completed.",
                                data={"response_id": response_id},
                            )
                    final_answer = "".join(answer_parts).strip() or completed_answer
                    if not final_answer:
                        self.store.append_event(
                            task_id,
                            event_type="model.no_output_captured",
                            message="Model completed but no output text was captured.",
                            data={"observed_events": observed_events},
                        )
                    saved = self.store.update_task(
                        task_id,
                        final_answer=final_answer,
                        previous_response_id=latest_response_id,
                    )
                    self._write_artifact(saved)
                    self.store.append_event(
                        task_id,
                        event_type="task.completed",
                        message="Task completed.",
                        data={"response_id": latest_response_id},
                    )
                    self.store.update_task(task_id, status="completed", completed_at=utc_now())
                    return
                except Exception as exc:
                    current = self.store.get_task(task_id)
                    if current is not None and current.attempt_count < current.max_attempts:
                        self.store.update_task(task_id, status="queued", error=str(exc))
                        self.store.append_event(
                            task_id,
                            event_type="task.retry_scheduled",
                            message=str(exc),
                            data={
                                "attempt_count": current.attempt_count,
                                "max_attempts": current.max_attempts,
                            },
                        )
                        continue
                    try:
                        self.store.update_task(task_id, error=str(exc))
                        self.store.append_event(
                            task_id,
                            event_type="task.failed",
                            message=str(exc),
                        )
                        self.store.update_task(task_id, status="failed", completed_at=utc_now())
                    except Exception:
                        pass
                    return
        finally:
            with self._lock:
                self._futures.pop(task_id, None)

    def _write_artifact(self, task: TaskRecord) -> None:
        if self.artifact_dir is None:
            return
        filename = {
            "poc-strategy-planner": "poc-strategy-report.md",
            "poc-deck-outline": "deck-outline.md",
        }.get(task.context.get("skill_id"), "result.md")
        path = self.artifact_dir / task.id / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        skill_id = task.context.get("skill_id")
        skill_line = f"Skill ID: {skill_id}\n" if isinstance(skill_id, str) and skill_id else ""
        final_answer = task.final_answer or "(No final answer captured.)"
        path.write_text(
            f"# Task Result\n\nTask ID: {task.id}\n{skill_line}\n{final_answer}\n",
            encoding="utf-8",
        )


def task_to_public_dict(task: TaskRecord) -> dict[str, Any]:
    return task.to_dict()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _replace_task(task: TaskRecord, **changes: Any) -> TaskRecord:
    return replace(task, **changes)


def _coerce_mode(value: Any) -> TaskMode:
    if value not in {"research", "code"}:
        raise ValueError("mode must be research or code")
    return value


def _coerce_status(value: Any) -> TaskStatus:
    if value not in {
        "queued",
        "running",
        "waiting_for_approval",
        "completed",
        "failed",
        "cancelled",
    }:
        raise ValueError("unknown task status")
    return value


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_int(value: Any, *, default: int) -> int:
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _json_payload(event: SseEvent) -> Mapping[str, Any]:
    try:
        payload = event.json()
    except Exception:
        return {"text": event.data}
    return payload if isinstance(payload, dict) else {}


def _extract_delta(event: SseEvent, payload: Mapping[str, Any]) -> str:
    if event.event != "response.output_text.delta" and payload.get("type") != "response.output_text.delta":
        return ""
    delta = payload.get("delta")
    return delta if isinstance(delta, str) else ""


def _extract_done_output_text(event: SseEvent, payload: Mapping[str, Any]) -> str:
    if event.event == "response.output_text.done" or payload.get("type") == "response.output_text.done":
        text = payload.get("text")
        return text.strip() if isinstance(text, str) else ""
    if "output" in event.event and event.event.endswith(".done"):
        return _extract_text_fields(payload)
    return ""


def _extract_text_fields(value: Any) -> str:
    if isinstance(value, dict):
        parts = []
        for key, child in value.items():
            if key in {"text", "content"} and isinstance(child, str):
                parts.append(child)
            elif isinstance(child, (dict, list)):
                parts.append(_extract_text_fields(child))
        return "".join(parts).strip()
    if isinstance(value, list):
        return "".join(_extract_text_fields(item) for item in value).strip()
    return ""


def _extract_response_id(payload: Mapping[str, Any]) -> str | None:
    response = payload.get("response")
    if isinstance(response, dict) and isinstance(response.get("id"), str):
        return response["id"]
    if payload.get("type") == "response.completed" and isinstance(payload.get("id"), str):
        return payload["id"]
    return None


def _extract_completed_output_text(payload: Mapping[str, Any]) -> str:
    response = payload.get("response")
    output = response.get("output") if isinstance(response, dict) else payload.get("output")
    if not isinstance(output, list):
        return ""

    parts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for content_item in content:
            if not isinstance(content_item, dict):
                continue
            if content_item.get("type") not in {"output_text", "text"}:
                continue
            text = content_item.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts).strip()
