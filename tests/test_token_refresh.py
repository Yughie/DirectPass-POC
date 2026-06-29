from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from directpass_harness import (
    AuthStream,
    FilePkceTokenStore,
    JsonRpcError,
    RefreshedToken,
    RefreshingTokenVerifier,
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


class TokenRefreshTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.clock = MutableClock(1_900_000_000)
        self.store = FilePkceTokenStore(
            Path(self.tempdir.name) / "tokens.json",
            clock=self.clock,
        )

    def test_expired_token_refreshes_before_dispatch_and_persists_replacement(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            access_token="expired-access",
            refresh_token="refresh-1",
            expires_in_seconds=1,
            scopes=["rpc:echo"],
        )
        self.clock.advance(2)
        refresh_client = RecordingRefreshClient(
            RefreshedToken(
                access_token="fresh-access",
                refresh_token="refresh-2",
                expires_in_seconds=60,
                scopes=("rpc:echo", "rpc:extra"),
            )
        )
        stream = AuthStream(
            RefreshingTokenVerifier(self.store, refresh_client, clock=self.clock),
            {"echo": self.echo},
        )

        response = stream.handle_line(
            '{"jsonrpc":"2.0","id":"refresh","method":"echo","auth":"Bearer expired-access"}'
        )

        self.assertEqual(response["result"], {"subject": "user-123"})
        self.assertEqual(refresh_client.calls, ["refresh-1"])

        stored = self.store.get_token_record("user-123")
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.access_token, "fresh-access")
        self.assertEqual(stored.refresh_token, "refresh-2")
        self.assertEqual(stored.scopes, ("rpc:echo", "rpc:extra"))

    def test_unexpired_token_dispatches_without_refresh(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            access_token="current-access",
            refresh_token="refresh-1",
            expires_in_seconds=60,
            scopes=["rpc:echo"],
        )
        refresh_client = RecordingRefreshClient(
            RefreshedToken(access_token="unused", expires_in_seconds=60)
        )
        stream = AuthStream(
            RefreshingTokenVerifier(self.store, refresh_client, clock=self.clock),
            {"echo": self.echo},
        )

        response = stream.handle_line(
            '{"jsonrpc":"2.0","id":"current","method":"echo","auth":"Bearer current-access"}'
        )

        self.assertEqual(response["result"], {"subject": "user-123"})
        self.assertEqual(refresh_client.calls, [])

    def test_expired_token_without_refresh_token_is_unauthorized(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            access_token="expired-access",
            expires_in_seconds=1,
            scopes=["rpc:echo"],
        )
        self.clock.advance(2)
        stream = AuthStream(
            RefreshingTokenVerifier(
                self.store,
                RecordingRefreshClient(RefreshedToken(access_token="unused", expires_in_seconds=60)),
                clock=self.clock,
            ),
            {"echo": self.echo},
        )

        response = stream.handle_line(
            '{"jsonrpc":"2.0","id":"expired","method":"echo","auth":"Bearer expired-access"}'
        )

        self.assertEqual(response["error"]["code"], -32001)

    def echo(self, _request, context):
        context.require_scope("rpc:echo")
        return {"subject": context.subject}


if __name__ == "__main__":
    unittest.main()
