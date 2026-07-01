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
        self.assertIn("model.delta", [event.type for event in completed.events])
        self.assertIn("task.completed", [event.type for event in completed.events])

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
        self.assertEqual(failed.events[-1].type, "task.failed")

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


def wait_for_terminal(store: FileTaskStore, task_id: str) -> TaskRecord:
    deadline = time.time() + 3
    while time.time() < deadline:
        task = store.get_task(task_id)
        assert task is not None
        if task.status in {"completed", "failed", "cancelled"}:
            return task
        time.sleep(0.01)
    raise AssertionError("task did not finish")


if __name__ == "__main__":
    unittest.main()
