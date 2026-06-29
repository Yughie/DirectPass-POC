from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from directpass_harness import NativeMcpToolLoop, ToolValidationError


class NativeMcpToolLoopTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.root = Path(self.tempdir.name)
        (self.root / "notes.txt").write_text("tool output", encoding="utf-8")
        self.loop = NativeMcpToolLoop(workspace_root=self.root)

    def test_tool_call_pauses_for_validation_before_execution(self) -> None:
        proposal = self.loop.propose(
            {"id": "call-1", "name": "read_file", "arguments": {"path": "notes.txt"}}
        )

        self.assertFalse(proposal.approved)
        self.assertEqual(self.loop.pending(), (proposal,))
        with self.assertRaises(ToolValidationError):
            self.loop.execute("call-1")

    def test_approved_read_file_result_can_be_piped_to_stream(self) -> None:
        self.loop.propose(
            {"id": "call-1", "name": "read_file", "arguments": {"path": "notes.txt"}}
        )
        self.loop.approve("call-1")

        result = self.loop.execute("call-1")
        event = self.loop.submit_result_to_stream(result)

        self.assertTrue(result.ok)
        self.assertEqual(result.content, "tool output")
        self.assertEqual(event["event"], "tool_result")
        self.assertEqual(event["tool_call_id"], "call-1")
        self.assertEqual(event["content"], "tool output")
        self.assertEqual(self.loop.pending(), ())

    def test_read_file_cannot_escape_workspace(self) -> None:
        self.loop.propose(
            {"id": "call-1", "name": "read_file", "arguments": {"path": "../secret.txt"}}
        )
        self.loop.approve("call-1")

        result = self.loop.execute("call-1")

        self.assertFalse(result.ok)
        self.assertEqual(result.error, "read_file path escapes workspace")

    def test_rejects_unsupported_tool_schema(self) -> None:
        with self.assertRaises(ToolValidationError):
            self.loop.propose({"id": "call-1", "name": "delete_file", "arguments": {}})


if __name__ == "__main__":
    unittest.main()
