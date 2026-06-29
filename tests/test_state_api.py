import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_harness.app import app, metrics_hub, read_state
from agent_harness import app as app_module
from directpass_harness import FilePkceTokenStore


class StateApiTest(unittest.TestCase):
    def test_backend_declares_cors_for_frontend_dev_server(self) -> None:
        source = app_module.Path(app_module.__file__).read_text(encoding="utf-8")

        self.assertIn("CORSMiddleware", source)
        self.assertIn("http://127.0.0.1:5173", source)
        self.assertIn("allow_methods=[\"*\"]", source)

    def test_api_state_returns_session_map(self) -> None:
        self.assertIsNotNone(app)

        self.assertEqual(app_module.api_state(), read_state())

    def test_api_auth_start_redirects_to_authorization_url_and_stores_pkce(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FilePkceTokenStore(Path(tempdir) / "tokens.json")
            original_store = app_module.token_store
            app_module.token_store = store
            self.addCleanup(setattr, app_module, "token_store", original_store)

            with patch.dict(
                os.environ,
                {
                    "DIRECTPASS_AUTHORIZATION_URL": "https://auth.example/authorize",
                    "DIRECTPASS_CLIENT_ID": "client-123",
                    "DIRECTPASS_REDIRECT_URI": "http://127.0.0.1:8000/api/auth/callback",
                },
            ):
                response = app_module.api_auth_start()

            location = response.headers["location"]
            self.assertTrue(location.startswith("https://auth.example/authorize?"))
            self.assertIn("response_type=code", location)
            self.assertIn("client_id=client-123", location)
            self.assertIn("code_challenge_method=S256", location)
            query = app_module.parse.parse_qs(app_module.parse.urlparse(location).query)
            state = query["state"][0]
            verifier = store.consume_pkce_verifier(state)
            self.assertGreaterEqual(len(verifier), 43)

    def test_api_auth_callback_exchanges_code_and_persists_token_record(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FilePkceTokenStore(Path(tempdir) / "tokens.json")
            record = store.create_pkce_record(
                state="state-1",
                redirect_uri="http://127.0.0.1:8000/api/auth/callback",
                scopes=["openid"],
                code_verifier="A" * 64,
            )
            captured = {}

            def exchange(**kwargs):
                captured.update(kwargs)
                return {
                    "sub": "user-123",
                    "access_token": "access-1",
                    "refresh_token": "refresh-1",
                    "expires_in": 120,
                    "token_type": "Bearer",
                    "scope": "openid profile",
                }

            original_store = app_module.token_store
            original_exchange = app_module.auth_code_exchanger
            app_module.token_store = store
            app_module.auth_code_exchanger = exchange
            self.addCleanup(setattr, app_module, "token_store", original_store)
            self.addCleanup(setattr, app_module, "auth_code_exchanger", original_exchange)

            response = app_module.api_auth_callback(code="code-1", state=record.state)

            self.assertEqual(response.status_code, 303)
            self.assertEqual(captured["code"], "code-1")
            self.assertEqual(captured["code_verifier"], "A" * 64)
            stored = store.get_token_record("user-123")
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(stored.access_token, "access-1")
            self.assertEqual(stored.refresh_token, "refresh-1")
            self.assertEqual(stored.scopes, ("openid", "profile"))

    def test_api_stream_sends_connection_and_metric_events(self) -> None:
        websocket = FakeWebSocket(stop_after=2)
        metric = {
            "event": "tool_step",
            "tool": "make check",
            "status": "running",
        }

        async def exercise_stream() -> None:
            task = asyncio.create_task(app_module.api_stream(websocket))
            while not metrics_hub.has_clients:
                await asyncio.sleep(0)
            await metrics_hub.broadcast(metric)
            await task

        asyncio.run(exercise_stream())

        connected = websocket.sent[0]
        self.assertEqual(connected["event"], "connected")
        self.assertEqual(connected["active_task_id"], read_state()["active_task_id"])
        self.assertEqual(websocket.sent[1], metric)


class FakeWebSocket:
    def __init__(self, *, stop_after: int) -> None:
        self.stop_after = stop_after
        self.accepted = False
        self.sent: list[dict] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)
        if len(self.sent) >= self.stop_after:
            raise app_module.WebSocketDisconnect()


if __name__ == "__main__":
    unittest.main()
