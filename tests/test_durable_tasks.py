from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from directpass_harness import (
    DurableTaskWorker,
    FileTaskStore,
    SseEvent,
    TaskRecord,
    ToolApprovalRequest,
    ToolExecutionResult,
)


class DurableTaskTest(unittest.TestCase):
    def test_file_task_store_persists_task_events_and_cancellation(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(mode="research", prompt="Study durable tasks")

            store.append_event(
                task.id,
                event_type="task.queued",
                message="Task queued.",
                data={"mode": "research"},
            )
            cancelled = store.request_cancel(task.id)

            reloaded = FileTaskStore(Path(tempdir) / "tasks.json").get_task(task.id)

        self.assertEqual(cancelled.status, "cancelled")
        self.assertIsNotNone(reloaded)
        assert reloaded is not None
        self.assertEqual(reloaded.prompt, "Study durable tasks")
        self.assertEqual(reloaded.status, "cancelled")
        self.assertEqual([event.type for event in reloaded.events], ["task.queued", "task.cancelled"])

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

        self.assertCountEqual([task.id for task in recovered], [queued.id, running.id])
        assert recovered_running is not None
        assert recovered_waiting is not None
        self.assertEqual(recovered_running.status, "queued")
        self.assertIn("task.recovered", [event.type for event in recovered_running.events])
        self.assertEqual(recovered_waiting.status, "waiting_for_approval")

    def test_recovered_running_task_resumes_from_store_and_completes(self) -> None:
        class InterruptedProvider:
            def stream_task(self, task: TaskRecord):
                yield SseEvent(event="response.output_text.delta", data='{"delta":"before restart"}')
                raise SystemExit("simulated process crash")

        class RecoveredProvider:
            def stream_task(self, task: TaskRecord):
                yield SseEvent(event="response.output_text.delta", data='{"delta":"after restart"}')
                yield SseEvent(
                    event="response.completed",
                    data='{"type":"response.completed","response":{"id":"resp_recovered"}}',
                )

        with TemporaryDirectory() as tempdir:
            task_path = Path(tempdir) / "tasks.json"
            store = FileTaskStore(task_path)
            task = store.create_task(mode="research", prompt="Recover this task")
            DurableTaskWorker(store=store, provider=InterruptedProvider()).submit(task.id)

            in_progress = wait_for_event(store, task.id, "model.streaming")
            self.assertEqual(in_progress.status, "running")

            restarted_store = FileTaskStore(task_path)
            recovered = restarted_store.recover_interrupted_tasks()
            DurableTaskWorker(store=restarted_store, provider=RecoveredProvider()).submit(task.id)
            completed = wait_for_terminal(restarted_store, task.id)

        self.assertEqual([task.id for task in recovered], [task.id])
        self.assertEqual(completed.status, "completed")
        self.assertEqual(completed.final_answer, "after restart")
        self.assertEqual(completed.previous_response_id, "resp_recovered")
        self.assertIn("task.recovered", [event.type for event in completed.events])
        self.assertEqual(completed.attempt_count, 2)

    def test_worker_records_model_output_and_completion(self) -> None:
        class FakeProvider:
            def stream_task(self, task: TaskRecord):
                yield SseEvent(
                    event="response.output_text.delta",
                    data='{"delta":"hello "}',
                )
                yield SseEvent(
                    event="response.output_text.delta",
                    data='{"delta":"world"}',
                )
                yield SseEvent(
                    event="response.completed",
                    data='{"type":"response.completed","response":{"id":"resp_1"}}',
                )

        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(mode="code", prompt="Add a test")
            worker = DurableTaskWorker(store=store, provider=FakeProvider())
            worker.submit(task.id)

            completed = wait_for_terminal(store, task.id)

        self.assertEqual(completed.status, "completed")
        self.assertEqual(completed.final_answer, "hello world")
        self.assertEqual(completed.previous_response_id, "resp_1")
        self.assertIn("task.started", [event.type for event in completed.events])
        self.assertIn("model.streaming", [event.type for event in completed.events])
        self.assertIn("task.completed", [event.type for event in completed.events])

    def test_worker_writes_result_artifact_after_completion(self) -> None:
        class FakeProvider:
            def stream_task(self, task: TaskRecord):
                yield SseEvent(event="response.output_text.delta", data='{"delta":"done"}')

        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            store = FileTaskStore(root / "tasks.json")
            task = store.create_task(
                mode="research",
                prompt="Status",
                context={"skill_id": "project-status"},
            )
            worker = DurableTaskWorker(
                store=store,
                provider=FakeProvider(),
                artifact_dir=root / "artifacts",
            )
            planner_task = store.create_task(
                mode="research",
                prompt="Plan a POC",
                context={"skill_id": "poc-strategy-planner"},
            )
            deck_task = store.create_task(
                mode="research",
                prompt="Outline the deck",
                context={"skill_id": "poc-deck-outline"},
            )
            for queued_task in (task, planner_task, deck_task):
                worker.submit(queued_task.id)

            completed = wait_for_terminal(store, task.id)
            planner_completed = wait_for_terminal(store, planner_task.id)
            deck_completed = wait_for_terminal(store, deck_task.id)
            artifact = root / "artifacts" / task.id / "result.md"
            planner_artifact = root / "artifacts" / planner_task.id / "poc-strategy-report.md"
            deck_artifact = root / "artifacts" / deck_task.id / "deck-outline.md"
            artifact_text = artifact.read_text(encoding="utf-8")
            planner_artifact_text = planner_artifact.read_text(encoding="utf-8")
            deck_artifact_text = deck_artifact.read_text(encoding="utf-8")

        self.assertEqual(completed.final_answer, "done")
        self.assertEqual(planner_completed.final_answer, "done")
        self.assertEqual(deck_completed.final_answer, "done")
        self.assertIn("Skill ID: poc-strategy-planner", planner_artifact_text)
        self.assertIn("Skill ID: poc-deck-outline", deck_artifact_text)
        self.assertEqual(
            artifact_text,
            f"# Task Result\n\nTask ID: {task.id}\nSkill ID: project-status\n\ndone\n",
        )

    def test_worker_uses_output_text_done_when_deltas_are_absent(self) -> None:
        class DoneOnlyProvider:
            def stream_task(self, task: TaskRecord):
                yield SseEvent(
                    event="response.output_text.done",
                    data='{"type":"response.output_text.done","text":"final report"}',
                )

        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            store = FileTaskStore(root / "tasks.json")
            task = store.create_task(mode="research", prompt="Write report")
            worker = DurableTaskWorker(
                store=store,
                provider=DoneOnlyProvider(),
                artifact_dir=root / "artifacts",
            )
            worker.submit(task.id)

            completed = wait_for_terminal(store, task.id)
            artifact_text = (root / "artifacts" / task.id / "result.md").read_text(encoding="utf-8")

        self.assertEqual(completed.final_answer, "final report")
        self.assertIn("final report", artifact_text)

    def test_worker_uses_output_item_done_text_when_deltas_are_absent(self) -> None:
        class DoneItemProvider:
            def stream_task(self, task: TaskRecord):
                yield SseEvent(
                    event="response.output_item.done",
                    data='{"type":"response.output_item.done","item":{"content":[{"text":"item report"}]}}',
                )

        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(mode="research", prompt="Write report")
            worker = DurableTaskWorker(store=store, provider=DoneItemProvider())
            worker.submit(task.id)

            completed = wait_for_terminal(store, task.id)

        self.assertEqual(completed.final_answer, "item report")

    def test_worker_uses_completed_response_output_when_deltas_are_absent(self) -> None:
        class CompletedOnlyProvider:
            def stream_task(self, task: TaskRecord):
                yield SseEvent(
                    event="response.completed",
                    data=(
                        '{"type":"response.completed","response":{"id":"resp_2",'
                        '"output":[{"type":"message","role":"assistant","content":['
                        '{"type":"output_text","text":"final memo"}]}]}}'
                    ),
                )

        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(mode="research", prompt="Write a memo")
            worker = DurableTaskWorker(store=store, provider=CompletedOnlyProvider())
            worker.submit(task.id)

            completed = wait_for_terminal(store, task.id)

        self.assertEqual(completed.status, "completed")
        self.assertEqual(completed.final_answer, "final memo")
        self.assertEqual(completed.previous_response_id, "resp_2")

    def test_worker_records_failure(self) -> None:
        class FailingProvider:
            def stream_task(self, task: TaskRecord):
                raise RuntimeError("provider unavailable")
                yield

        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(mode="research", prompt="Run research")
            worker = DurableTaskWorker(store=store, provider=FailingProvider())
            worker.submit(task.id)

            failed = wait_for_terminal(store, task.id)

        self.assertEqual(failed.status, "failed")
        self.assertEqual(failed.error, "provider unavailable")
        self.assertEqual(failed.attempt_count, 2)
        self.assertEqual(failed.events[-1].type, "task.failed")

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

    def test_tool_contract_types_are_available_for_future_approval_flow(self) -> None:
        approval = ToolApprovalRequest(
            id="approval-1",
            task_id="task-1",
            tool_name="read_file",
            arguments={"path": "README.md"},
            reason="Inspect project instructions",
        )
        result = ToolExecutionResult(
            approval_id=approval.id,
            tool_name=approval.tool_name,
            ok=True,
            content="ok",
        )

        self.assertEqual(result.approval_id, "approval-1")
        self.assertEqual(result.tool_name, "read_file")


def wait_for_event(store: FileTaskStore, task_id: str, event_type: str) -> TaskRecord:
    deadline = time.time() + 3
    while time.time() < deadline:
        task = store.get_task(task_id)
        assert task is not None
        if event_type in {event.type for event in task.events}:
            return task
        time.sleep(0.01)
    raise AssertionError(f"task did not record {event_type}")


def wait_for_terminal(store: FileTaskStore, task_id: str) -> TaskRecord:
    deadline = time.time() + 3
    while time.time() < deadline:
        task = store.get_task(task_id)
        assert task is not None
        if task.status in {"completed", "failed", "cancelled"}:
            expected_event = f"task.{task.status}"
            if expected_event in {event.type for event in task.events}:
                return task
        time.sleep(0.01)
    raise AssertionError("task did not finish")


if __name__ == "__main__":
    unittest.main()
