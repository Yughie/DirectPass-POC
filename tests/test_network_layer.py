from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from directpass_harness import (
    CodexResponsesConnector,
    DirectPassNetworkClient,
    DirectPassNetworkError,
    FilePkceTokenStore,
    RefreshedToken,
)


class MutableClock:
    def __init__(self, value: int) -> None:
        self.value = value

    def __call__(self) -> int:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value += seconds


class RecordingRefreshClient:
    def __init__(self, token: RefreshedToken) -> None:
        self.token = token
        self.calls: list[str] = []

    def refresh(self, refresh_token: str) -> RefreshedToken:
        self.calls.append(refresh_token)
        return self.token


class NetworkLayerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.clock = MutableClock(2_000_000_000)
        self.store = FilePkceTokenStore(
            Path(self.tempdir.name) / "tokens.json",
            clock=self.clock,
        )

    def test_live_user_request_uses_stored_token_and_chatgpt_account_header(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            access_token="access-1",
            refresh_token="refresh-1",
            expires_in_seconds=60,
            scopes=["codex:responses"],
        )
        captured = {}

        def transport(url, headers, body):
            captured["headers"] = dict(headers)
            captured["body"] = body
            return ['event: response.output_text.delta\n', 'data: {"delta":"hi"}\n', "\n"]

        client = DirectPassNetworkClient(
            store=self.store,
            connector=CodexResponsesConnector(transport=transport),
        )

        events = list(
            client.stream_user_request(
                subject="user-123",
                account_id="account-abc",
                payload="hello",
            )
        )

        self.assertEqual(captured["headers"]["authorization"], "Bearer access-1")
        self.assertEqual(captured["headers"]["chatgpt-account-id"], "account-abc")
        request_payload = json.loads(captured["body"].decode("utf-8"))
        self.assertIsInstance(request_payload["input"], list)
        self.assertEqual(request_payload["input"][0]["content"][0]["type"], "input_text")
        self.assertEqual(request_payload["input"][0]["content"][0]["text"], "hello")
        self.assertEqual(events[0].json(), {"delta": "hi"})

    def test_expired_stored_token_refreshes_and_persists_before_streaming(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            account_id="account-abc",
            access_token="expired",
            refresh_token="refresh-1",
            expires_in_seconds=1,
        )
        self.clock.advance(2)
        refresh_client = RecordingRefreshClient(
            RefreshedToken(
                access_token="fresh",
                refresh_token="refresh-2",
                expires_in_seconds=120,
                scopes=("codex:responses",),
            )
        )
        captured = {}

        def transport(_url, headers, _body):
            captured["headers"] = dict(headers)
            return ['data: {"ok":true}\n', "\n"]

        client = DirectPassNetworkClient(
            store=self.store,
            connector=CodexResponsesConnector(transport=transport),
            refresh_client=refresh_client,
        )

        events = list(client.stream_user_request(subject="user-123", payload={"input": "hi"}))

        self.assertEqual(refresh_client.calls, ["refresh-1"])
        self.assertEqual(captured["headers"]["authorization"], "Bearer fresh")
        self.assertEqual(captured["headers"]["chatgpt-account-id"], "account-abc")
        self.assertEqual(events[0].json(), {"ok": True})
        stored = self.store.get_token_record("user-123")
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.account_id, "account-abc")
        self.assertEqual(stored.access_token, "fresh")
        self.assertEqual(stored.refresh_token, "refresh-2")

    def test_missing_subject_token_fails_before_streaming(self) -> None:
        client = DirectPassNetworkClient(
            store=self.store,
            connector=CodexResponsesConnector(transport=lambda _url, _headers, _body: []),
        )

        with self.assertRaises(DirectPassNetworkError):
            list(client.stream_user_request(subject="missing", payload="hi"))


if __name__ == "__main__":
    unittest.main()
