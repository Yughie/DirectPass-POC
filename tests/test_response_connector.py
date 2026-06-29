import json
import unittest

from directpass_harness import (
    CODEX_RESPONSES_URL,
    AuthContext,
    CodexResponsesConnector,
    parse_sse_lines,
)


class ResponseConnectorTest(unittest.TestCase):
    def test_stream_posts_to_codex_responses_with_auth_and_account_headers(self) -> None:
        captured = {}

        def transport(url, headers, body):
            captured["url"] = url
            captured["headers"] = dict(headers)
            captured["body"] = body
            return [
                "event: response.output_text.delta\n",
                'data: {"delta":"hello"}\n',
                "\n",
            ]

        connector = CodexResponsesConnector(transport=transport)
        context = AuthContext(
            subject="user-123",
            scopes=frozenset(),
            claims={
                "access_token": "active-token",
                "chatgpt-account-id": "account-1",
            },
        )

        events = list(connector.stream(context, {"input": "hi"}))

        self.assertEqual(captured["url"], CODEX_RESPONSES_URL)
        self.assertEqual(captured["headers"]["authorization"], "Bearer active-token")
        self.assertEqual(captured["headers"]["chatgpt-account-id"], "account-1")
        self.assertEqual(json.loads(captured["body"].decode("utf-8")), {"input": "hi"})
        self.assertEqual(events[0].event, "response.output_text.delta")
        self.assertEqual(events[0].json(), {"delta": "hello"})

    def test_parse_sse_lines_handles_ids_comments_and_multiline_data(self) -> None:
        events = list(
            parse_sse_lines(
                [
                    ": keepalive\n",
                    "id: evt-1\n",
                    "event: message\n",
                    "data: first\n",
                    "data: second\n",
                    "\n",
                ]
            )
        )

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_id, "evt-1")
        self.assertEqual(events[0].data, "first\nsecond")

    def test_stream_requires_access_token_and_account_claims(self) -> None:
        connector = CodexResponsesConnector(transport=lambda _url, _headers, _body: [])
        context = AuthContext(subject="user-123", scopes=frozenset(), claims={})

        with self.assertRaises(ValueError):
            list(connector.stream(context, {"input": "hi"}))


if __name__ == "__main__":
    unittest.main()
