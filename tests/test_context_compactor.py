import unittest

from directpass_harness import ContextCompactor, ContextMessage


class ContextCompactorTest(unittest.TestCase):
    def test_under_budget_messages_are_returned_without_summary(self) -> None:
        compactor = ContextCompactor(max_chars=200)
        messages = [
            ContextMessage(role="system", content="Follow the project rules."),
            ContextMessage(role="user", content="Implement F03."),
        ]

        result = compactor.compact(messages)

        self.assertEqual(result.messages, tuple(messages))
        self.assertEqual(result.omitted_count, 0)
        self.assertEqual(result.original_chars, result.compacted_chars)

    def test_over_budget_context_summarizes_middle_messages(self) -> None:
        compactor = ContextCompactor(max_chars=180, preserve_recent=2, summary_budget=80)
        messages = [
            ContextMessage(role="system", content="System contract stays visible."),
            ContextMessage(role="user", content="Old requirement one needs a concise trace."),
            ContextMessage(role="assistant", content="Old implementation detail should be summarized."),
            ContextMessage(role="user", content="Newest request must remain verbatim."),
            ContextMessage(role="assistant", content="Newest response draft must remain verbatim."),
        ]

        result = compactor.compact(messages)

        self.assertEqual(result.messages[0], messages[0])
        self.assertEqual(result.messages[-2:], tuple(messages[-2:]))
        self.assertEqual(result.omitted_count, 2)
        self.assertEqual(result.messages[1].role, "system")
        self.assertIn("Compacted 2 earlier messages", result.messages[1].content)
        self.assertLessEqual(result.compacted_chars, result.original_chars)

    def test_pinned_messages_survive_compaction(self) -> None:
        compactor = ContextCompactor(max_chars=140, preserve_recent=1, summary_budget=60)
        pinned = ContextMessage(
            role="user",
            content="Pinned security constraint.",
            metadata={"pinned": True},
        )
        messages = [
            ContextMessage(role="system", content="Core instruction."),
            pinned,
            ContextMessage(role="assistant", content="Older verbose progress update " * 4),
            ContextMessage(role="user", content="Latest turn."),
        ]

        result = compactor.compact(messages)

        self.assertIn(pinned, result.messages)
        self.assertEqual(result.messages[-1], messages[-1])

    def test_mapping_messages_are_normalized(self) -> None:
        compactor = ContextCompactor(max_chars=100)

        result = compactor.compact([{"role": "user", "content": "hello", "extra": "kept"}])

        self.assertEqual(result.messages[0].role, "user")
        self.assertEqual(result.messages[0].content, "hello")
        self.assertEqual(result.messages[0].metadata, {"extra": "kept"})


if __name__ == "__main__":
    unittest.main()
