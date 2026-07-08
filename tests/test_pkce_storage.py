import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from directpass_harness import (
    FilePkceTokenStore,
    PkceStorageError,
    code_challenge_s256,
    generate_code_verifier,
)


class MutableClock:
    def __init__(self, value: int) -> None:
        self.value = value

    def __call__(self) -> int:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value += seconds


class PkceStorageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.clock = MutableClock(1_800_000_000)
        self.path = Path(self.tempdir.name) / "tokens.json"
        self.store = FilePkceTokenStore(self.path, clock=self.clock)

    def test_pkce_record_stores_s256_challenge_and_consumes_once(self) -> None:
        verifier = "A" * 64

        record = self.store.create_pkce_record(
            state="state-1",
            redirect_uri="https://client.example/callback",
            scopes=["openid", "profile", "openid"],
            ttl_seconds=300,
            code_verifier=verifier,
        )

        self.assertEqual(record.code_challenge, code_challenge_s256(verifier))
        self.assertEqual(record.code_challenge_method, "S256")
        self.assertEqual(record.scopes, ("openid", "profile"))
        self.assertEqual(self.store.consume_pkce_verifier("state-1"), verifier)
        with self.assertRaises(PkceStorageError):
            self.store.consume_pkce_verifier("state-1")

    def test_expired_pkce_state_is_removed_and_rejected(self) -> None:
        self.store.create_pkce_record(
            state="state-2",
            redirect_uri="https://client.example/callback",
            scopes=[],
            ttl_seconds=1,
            code_verifier="B" * 64,
        )
        self.clock.advance(2)

        with self.assertRaises(PkceStorageError):
            self.store.consume_pkce_verifier("state-2")

        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["pkce"], {})

    def test_token_records_are_persisted_loaded_and_revoked(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            account_id="account-abc",
            access_token="access",
            refresh_token="refresh",
            expires_in_seconds=60,
            scopes=["rpc:echo"],
        )

        reloaded = FilePkceTokenStore(self.path, clock=self.clock).get_token_record("user-123")

        self.assertIsNotNone(reloaded)
        assert reloaded is not None
        self.assertEqual(reloaded.account_id, "account-abc")
        self.assertEqual(reloaded.access_token, "access")
        self.assertEqual(reloaded.refresh_token, "refresh")
        self.assertEqual(reloaded.scopes, ("rpc:echo",))
        self.assertTrue(self.store.revoke_token_record("user-123"))
        self.assertIsNone(self.store.get_token_record("user-123"))

    def test_expired_token_is_not_returned(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            access_token="access",
            expires_in_seconds=1,
        )
        self.clock.advance(2)

        self.assertIsNone(self.store.get_token_record("user-123"))

    def test_expired_token_can_be_loaded_for_refresh(self) -> None:
        self.store.save_token_record(
            subject="user-123",
            access_token="access",
            expires_in_seconds=1,
        )
        self.clock.advance(2)

        record = self.store.get_token_record("user-123", include_expired=True)

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.access_token, "access")

    def test_latest_token_record_returns_most_recent_valid_login(self) -> None:
        self.store.save_token_record(
            subject="personal-user",
            access_token="personal-access",
            expires_in_seconds=60,
        )
        self.clock.advance(5)
        self.store.save_token_record(
            subject="school-user",
            access_token="school-access",
            expires_in_seconds=60,
        )

        record = self.store.latest_token_record()

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.subject, "school-user")

    def test_purge_expired_removes_pkce_and_token_records(self) -> None:
        self.store.create_pkce_record(
            state="old",
            redirect_uri="https://client.example/callback",
            scopes=[],
            ttl_seconds=1,
            code_verifier="C" * 64,
        )
        self.store.save_token_record(
            subject="old-user",
            access_token="access",
            expires_in_seconds=1,
        )
        self.clock.advance(2)

        self.assertEqual(self.store.purge_expired(), 2)

    def test_generated_verifier_is_pkce_compatible(self) -> None:
        verifier = generate_code_verifier()

        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        self.assertTrue(code_challenge_s256(verifier))


if __name__ == "__main__":
    unittest.main()
