import unittest

from agent_harness import app as app_module
from directpass_harness.network_layer import normalize_user_payload


class CodexPayloadTest(unittest.TestCase):
    def test_first_turn_payload_uses_responses_input_items(self) -> None:
        payload = app_module.compact_chat_payload({"message": "what tools are available?"})

        self.assertNotIn("messages", payload)
        self.assertIsInstance(payload["input"], list)
        self.assertEqual(len(payload["input"]), 1)
        user_item = payload["input"][0]
        self.assertEqual(user_item["type"], "message")
        self.assertNotIn("id", user_item)
        self.assertEqual(user_item["role"], "user")
        self.assertEqual(
            user_item["content"],
            [{"type": "input_text", "text": "what tools are available?"}],
        )
        self.assertIn("tools", payload)
        self.assertEqual(payload["tools"][0]["name"], "read_file")
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertTrue(payload["parallel_tool_calls"])
        self.assertFalse(payload["store"])
        self.assertTrue(payload["stream"])
        self.assertIn("what tools are available", payload["instructions"])

    def test_follow_up_payload_sends_previous_response_id(self) -> None:
        payload = app_module.compact_chat_payload(
            {
                "message": "continue",
                "previous_response_id": "resp_123",
            }
        )

        self.assertEqual(payload["previous_response_id"], "resp_123")
        self.assertEqual(payload["input"][0]["content"][0]["text"], "continue")

    def test_follow_up_payload_replays_history_when_previous_response_id_is_unsupported(self) -> None:
        payload = app_module.compact_chat_payload(
            {
                "message": "continue",
                "previous_response_id": "resp_123",
                "messages": [
                    {"role": "assistant", "content": "Ready for a live DirectPass request."},
                    {"role": "user", "content": "first question"},
                    {"role": "assistant", "content": "first answer"},
                    {"role": "user", "content": "continue"},
                ],
            },
            previous_response_id_supported=False,
        )

        self.assertNotIn("previous_response_id", payload)
        self.assertEqual(
            [item["role"] for item in payload["input"]],
            ["assistant", "user", "assistant", "user"],
        )
        self.assertEqual(
            [item["content"][0]["type"] for item in payload["input"]],
            ["output_text", "input_text", "output_text", "input_text"],
        )
        self.assertTrue(all("id" not in item for item in payload["input"]))
        self.assertEqual(payload["input"][-1]["content"][0]["text"], "continue")

    def test_network_layer_preserves_responses_payload_fields(self) -> None:
        payload = app_module.compact_chat_payload({"message": "hello"})

        normalized = normalize_user_payload(payload)

        self.assertEqual(normalized, payload)


if __name__ == "__main__":
    unittest.main()
