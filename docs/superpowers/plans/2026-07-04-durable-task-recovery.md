# Durable Task Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add restart recovery, attempt tracking, automatic retry, and manual retry for durable DirectPass tasks.

**Architecture:** Extend the existing JSON-backed durable task runtime. `FileTaskStore` owns persisted metadata and recovery transitions; `DurableTaskWorker` owns attempt execution and automatic retry; `agent_harness/app.py` wires startup recovery and the retry API.

**Tech Stack:** Python 3.11, FastAPI, unittest, existing JSON task store.

---

## File Structure

- `src/directpass_harness/durable_tasks.py`: task metadata fields, recovery helpers, retry transitions, worker retry behavior.
- `agent_harness/app.py`: startup recovery call and `POST /api/tasks/{task_id}/retry`.
- `src/directpass_harness/__init__.py`: no change expected; confirm exports remain valid after implementation.
- `tests/test_durable_tasks.py`: store metadata, recovery, and worker retry tests.
- `tests/test_state_api.py`: retry API and startup recovery tests.
- `notes/F22_DURABLE_TASK_RECOVERY.md`: short implementation note.

---

### Task 1: Persist Attempt Metadata

**Files:**
- Modify: `src/directpass_harness/durable_tasks.py`
- Test: `tests/test_durable_tasks.py`

- [ ] **Step 1: Write the failing metadata persistence test**

Add this test to `DurableTaskTest`:

```python
    def test_file_task_store_persists_attempt_metadata(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(mode="research", prompt="Study retries")

            updated = store.update_task(
                task.id,
                attempt_count=1,
                max_attempts=3,
                started_at="2026-07-04T00:00:00+00:00",
                completed_at="2026-07-04T00:01:00+00:00",
            )
            reloaded = FileTaskStore(Path(tempdir) / "tasks.json").get_task(task.id)

        self.assertEqual(updated.attempt_count, 1)
        self.assertIsNotNone(reloaded)
        assert reloaded is not None
        self.assertEqual(reloaded.attempt_count, 1)
        self.assertEqual(reloaded.max_attempts, 3)
        self.assertEqual(reloaded.started_at, "2026-07-04T00:00:00+00:00")
        self.assertEqual(reloaded.completed_at, "2026-07-04T00:01:00+00:00")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_durable_tasks.DurableTaskTest.test_file_task_store_persists_attempt_metadata`

Expected: FAIL because `TaskRecord` has no `attempt_count`, `max_attempts`, `started_at`, or `completed_at` fields.

- [ ] **Step 3: Add metadata fields**

In `TaskRecord`, add:

```python
    attempt_count: int = 0
    max_attempts: int = 2
    started_at: str | None = None
    completed_at: str | None = None
```

In `to_dict`, add:

```python
            "attempt_count": self.attempt_count,
            "max_attempts": self.max_attempts,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
```

In `from_dict`, add:

```python
            attempt_count=_optional_int(payload.get("attempt_count"), default=0),
            max_attempts=max(1, _optional_int(payload.get("max_attempts"), default=2)),
            started_at=_optional_str(payload.get("started_at")),
            completed_at=_optional_str(payload.get("completed_at")),
```

Add helper:

```python
def _optional_int(value: Any, *, default: int) -> int:
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
```

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_durable_tasks.DurableTaskTest.test_file_task_store_persists_attempt_metadata`

Expected: PASS.

---

### Task 2: Recover Queued And Stale Running Tasks

**Files:**
- Modify: `src/directpass_harness/durable_tasks.py`
- Test: `tests/test_durable_tasks.py`

- [ ] **Step 1: Write the failing recovery test**

Add this test:

```python
    def test_store_recovers_queued_and_running_tasks_only(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            queued = store.create_task(mode="research", prompt="Queued")
            running = store.create_task(mode="code", prompt="Running")
            waiting = store.create_task(mode="code", prompt="Waiting")
            failed = store.create_task(mode="research", prompt="Failed")
            store.update_task(running.id, status="running")
            store.update_task(waiting.id, status="waiting_for_approval")
            store.update_task(failed.id, status="failed")

            recovered = store.recover_interrupted_tasks()
            recovered_running = store.get_task(running.id)
            recovered_waiting = store.get_task(waiting.id)

        self.assertEqual([task.id for task in recovered], [queued.id, running.id])
        assert recovered_running is not None
        assert recovered_waiting is not None
        self.assertEqual(recovered_running.status, "queued")
        self.assertIn("task.recovered", [event.type for event in recovered_running.events])
        self.assertEqual(recovered_waiting.status, "waiting_for_approval")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_durable_tasks.DurableTaskTest.test_store_recovers_queued_and_running_tasks_only`

Expected: FAIL because `recover_interrupted_tasks` is missing.

- [ ] **Step 3: Implement recovery**

Add method to `FileTaskStore`:

```python
    def recover_interrupted_tasks(self) -> tuple[TaskRecord, ...]:
        recovered: list[TaskRecord] = []
        with self._lock:
            tasks = self._read_tasks()
            for task_id, task in list(tasks.items()):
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_durable_tasks.DurableTaskTest.test_store_recovers_queued_and_running_tasks_only`

Expected: PASS.

---

### Task 3: Add Worker Automatic Retry

**Files:**
- Modify: `src/directpass_harness/durable_tasks.py`
- Test: `tests/test_durable_tasks.py`

- [ ] **Step 1: Write the failing automatic retry test**

Add this test:

```python
    def test_worker_retries_provider_failure_until_success(self) -> None:
        class FlakyProvider:
            def __init__(self) -> None:
                self.calls = 0

            def stream_task(self, task: TaskRecord):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("temporary outage")
                yield SseEvent(event="response.output_text.delta", data='{"delta":"recovered"}')

        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(mode="research", prompt="Retry this")
            provider = FlakyProvider()
            worker = DurableTaskWorker(store=store, provider=provider)
            worker.submit(task.id)

            completed = wait_for_terminal(store, task.id)

        self.assertEqual(completed.status, "completed")
        self.assertEqual(completed.final_answer, "recovered")
        self.assertEqual(completed.attempt_count, 2)
        self.assertIn("task.retry_scheduled", [event.type for event in completed.events])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_durable_tasks.DurableTaskTest.test_worker_retries_provider_failure_until_success`

Expected: FAIL because provider failures currently mark the task failed immediately.

- [ ] **Step 3: Implement attempt start and retry scheduling**

In `_run_task`, before streaming, load the current task and update:

```python
            started_at = utc_now()
            task = self.store.update_task(
                task_id,
                status="running",
                attempt_count=task.attempt_count + 1,
                started_at=started_at,
                completed_at=None,
                error=None,
            )
```

In the exception handler, replace immediate failure with:

```python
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
                    self.submit(task_id)
                else:
                    self.store.update_task(
                        task_id,
                        status="failed",
                        error=str(exc),
                        completed_at=utc_now(),
                    )
                    self.store.append_event(
                        task_id,
                        event_type="task.failed",
                        message=str(exc),
                    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_durable_tasks.DurableTaskTest.test_worker_retries_provider_failure_until_success`

Expected: PASS.

---

### Task 4: Add Manual Retry API And Startup Recovery Wiring

**Files:**
- Modify: `agent_harness/app.py`
- Test: `tests/test_state_api.py`

- [ ] **Step 1: Write the failing retry API test**

Add this test to `StateApiTest`:

```python
    def test_retry_api_requeues_failed_task_and_submits_worker(self) -> None:
        class FakeWorker:
            def __init__(self) -> None:
                self.submitted = []

            def submit(self, task_id: str) -> None:
                self.submitted.append(task_id)

        with TemporaryDirectory() as tempdir:
            original_store = app_module.task_store
            original_worker = app_module.task_worker
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            worker = FakeWorker()
            app_module.task_store = store
            app_module.task_worker = worker
            self.addCleanup(setattr, app_module, "task_store", original_store)
            self.addCleanup(setattr, app_module, "task_worker", original_worker)
            task = store.create_task(mode="research", prompt="Retry me")
            store.update_task(task.id, status="failed", error="provider unavailable")

            retried = app_module.api_retry_task(task.id)
            rejected = app_module.api_retry_task(task.id)

        self.assertEqual(retried["status"], "queued")
        self.assertIsNone(retried["error"])
        self.assertEqual(worker.submitted, [task.id])
        self.assertEqual(rejected["error"], "task is not failed")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_state_api.StateApiTest.test_retry_api_requeues_failed_task_and_submits_worker`

Expected: FAIL because `api_retry_task` is missing.

- [ ] **Step 3: Implement app retry and recovery functions**

In `agent_harness/app.py`, add:

```python
def recover_durable_tasks() -> tuple[str, ...]:
    recovered = task_store.recover_interrupted_tasks()
    for task in recovered:
        task_worker.submit(task.id)
    return tuple(task.id for task in recovered)
```

Inside `lifespan`, call `recover_durable_tasks()` before `yield`.

Add endpoint:

```python
@app.post("/api/tasks/{task_id}/retry")
def api_retry_task(task_id: str) -> dict[str, Any]:
    try:
        task = task_store.retry_failed_task(task_id)
    except KeyError:
        return {"error": "task not found", "task_id": task_id}
    except ValueError:
        return {"error": "task is not failed", "task_id": task_id}
    task_worker.submit(task.id)
    stored = task_store.get_task(task.id) or task
    return task_to_public_dict(stored)
```

Add `retry_failed_task` to `FileTaskStore`:

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_state_api.StateApiTest.test_retry_api_requeues_failed_task_and_submits_worker`

Expected: PASS.

---

### Task 5: Verify Full F22 Task

**Files:**
- Create: `notes/F22_DURABLE_TASK_RECOVERY.md`
- Modify: `.agents/tasks/F22_DURABLE_TASK_RECOVERY.json`
- Modify: `.agents/state/session_map.json`
- Modify: `.agents/state/active_task.json`

- [ ] **Step 1: Add implementation note**

Create `notes/F22_DURABLE_TASK_RECOVERY.md`:

```markdown
# F22_DURABLE_TASK_RECOVERY Notes

- Added durable task attempt metadata for recovery and retry visibility.
- Startup recovery resubmits queued tasks and requeues stale running tasks.
- Provider failures retry automatically until max_attempts is reached.
- Manual retry is limited to failed tasks and reruns from saved prompt/context.
```

- [ ] **Step 2: Run focused tests**

Run: `$env:PYTHONPATH='src'; uv run --locked --no-sync python -m unittest tests.test_durable_tasks tests.test_state_api`

Expected: PASS.

- [ ] **Step 3: Run harness verification**

Run: `.\make.bat test`

Expected: PASS.

- [ ] **Step 4: Run active task verifier**

Run: `.\make.bat check`

Expected: PASS and F22 marked completed with non-null `last_verified_at`.
