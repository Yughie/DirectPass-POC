import asyncio
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_harness.app import app, metrics_hub, read_state
from agent_harness import app as app_module
from directpass_harness import CodexAPIError, FilePkceTokenStore, SseEvent
from directpass_harness import FileTaskStore, LocalSkillStore
from directpass_harness.chat_persistence import ChatPersistenceStore


def _jwt_with_claims(claims: dict[str, str]) -> str:
    header = {"alg": "none", "typ": "JWT"}

    def encode(payload: dict[str, str]) -> str:
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    return f"{encode(header)}.{encode(claims)}."


class StateApiTest(unittest.TestCase):
    def setUp(self) -> None:
        original_identity = app_module.active_chat_identity
        self.addCleanup(setattr, app_module, "active_chat_identity", original_identity)

    def restore_previous_response_support(self, original: dict[str, bool]) -> None:
        app_module.chat_previous_response_support.clear()
        app_module.chat_previous_response_support.update(original)

    def test_backend_declares_cors_for_frontend_dev_server(self) -> None:
        source = app_module.Path(app_module.__file__).read_text(encoding="utf-8")

        self.assertIn("CORSMiddleware", source)
        self.assertIn("http://127.0.0.1:5173", source)
        self.assertIn("allow_methods=[\"*\"]", source)

    def test_api_state_returns_session_map(self) -> None:
        self.assertIsNotNone(app)

        self.assertEqual(app_module.api_state(), read_state())

    def test_runtime_state_uses_directpass_directory(self) -> None:
        self.assertEqual(app_module.SESSION_MAP, app_module.LEGACY_SESSION_MAP)
        self.assertIn(".directpass", app_module.TOKEN_STORE.parts)
        self.assertIn(".directpass", app_module.TASK_STORE.parts)
        self.assertIn(".directpass", app_module.CHAT_STORE.parts)
        self.assertNotIn(".agents", app_module.TOKEN_STORE.parts)
        self.assertNotIn(".agents", app_module.TASK_STORE.parts)
        self.assertNotIn(".agents", app_module.CHAT_STORE.parts)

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
                    "DIRECTPASS_REDIRECT_URI": "http://localhost:1455/auth/callback",
                },
            ):
                response = app_module.api_auth_start()

            location = response.headers["location"]
            self.assertTrue(
                location.startswith(
                    "https://auth.example/authorize?"
                    "response_type=code&"
                    "client_id=client-123&"
                    "redirect_uri=http%3A%2F%2Flocalhost%3A1455%2Fauth%2Fcallback&"
                    "scope=openid+profile+email+offline_access&"
                    "id_token_add_organizations=true&"
                    "codex_cli_simplified_flow=true&"
                    "originator=openclaw&"
                    "code_challenge_method=S256&"
                )
            )
            query = app_module.parse.parse_qs(app_module.parse.urlparse(location).query)
            self.assertEqual(query["client_id"][0], "client-123")
            self.assertEqual(
                query["redirect_uri"][0],
                "http://localhost:1455/auth/callback",
            )
            self.assertEqual(query["scope"][0], "openid profile email offline_access")
            self.assertEqual(query["id_token_add_organizations"][0], "true")
            self.assertEqual(query["codex_cli_simplified_flow"][0], "true")
            self.assertEqual(query["originator"][0], "openclaw")
            self.assertEqual(query["code_challenge_method"][0], "S256")
            self.assertIn("code_challenge", query)
            state = query["state"][0]
            verifier = store.consume_pkce_verifier(state)
            self.assertGreaterEqual(len(verifier), 43)

    def test_authorization_url_uses_exact_static_openai_parameter_shape(self) -> None:
        with patch.dict(
            os.environ,
            {
                "DIRECTPASS_AUTHORIZATION_URL": "https://auth.example/authorize",
                "DIRECTPASS_CLIENT_ID": "client-123",
                    "DIRECTPASS_REDIRECT_URI": "http://localhost:1455/auth/callback",
            },
        ):
            location = app_module.build_authorization_url(
                state="state dynamic",
                code_challenge="challenge-dynamic",
            )

        self.assertEqual(
            location,
            "https://auth.example/authorize?"
            "response_type=code&"
            "client_id=client-123&"
            "redirect_uri=http%3A%2F%2Flocalhost%3A1455%2Fauth%2Fcallback&"
            "scope=openid+profile+email+offline_access&"
            "id_token_add_organizations=true&"
            "codex_cli_simplified_flow=true&"
            "originator=openclaw&"
            "code_challenge_method=S256&"
            "code_challenge=challenge-dynamic&"
            "state=state+dynamic",
        )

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
            self.assertEqual(
                captured["redirect_uri"],
                "http://localhost:1455/auth/callback",
            )
            stored = store.get_token_record("user-123")
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(stored.access_token, "access-1")
            self.assertEqual(stored.account_id, "user-123")
            self.assertEqual(stored.refresh_token, "refresh-1")
            self.assertEqual(stored.scopes, ("openid", "profile"))

    def test_api_auth_callback_uses_id_token_claims_for_chat_identity(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FilePkceTokenStore(Path(tempdir) / "tokens.json")
            record = store.create_pkce_record(
                state="state-oidc",
                redirect_uri="http://localhost:1455/auth/callback",
                scopes=["openid"],
                code_verifier="C" * 64,
            )

            def exchange(**_kwargs):
                return {
                    "access_token": "access-oidc",
                    "refresh_token": "refresh-oidc",
                    "expires_in": 120,
                    "token_type": "Bearer",
                    "scope": "openid profile email",
                    "id_token": _jwt_with_claims(
                        {
                            "sub": "real-user-sub",
                            "email": "person@example.com",
                        }
                    ),
                }

            original_store = app_module.token_store
            original_exchange = app_module.auth_code_exchanger
            original_identity = app_module.active_chat_identity
            app_module.token_store = store
            app_module.auth_code_exchanger = exchange
            self.addCleanup(setattr, app_module, "token_store", original_store)
            self.addCleanup(setattr, app_module, "auth_code_exchanger", original_exchange)
            self.addCleanup(setattr, app_module, "active_chat_identity", original_identity)

            app_module.api_auth_callback(code="code-oidc", state=record.state)

            stored = store.get_token_record("real-user-sub")
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(stored.account_id, "real-user-sub")
            self.assertEqual(app_module.current_chat_identity(), ("real-user-sub", "real-user-sub"))

    def test_auth_callback_switches_active_chat_identity(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FilePkceTokenStore(Path(tempdir) / "tokens.json")
            original_store = app_module.token_store
            original_exchange = app_module.auth_code_exchanger
            original_identity = app_module.active_chat_identity
            app_module.token_store = store
            self.addCleanup(setattr, app_module, "token_store", original_store)
            self.addCleanup(setattr, app_module, "auth_code_exchanger", original_exchange)
            self.addCleanup(setattr, app_module, "active_chat_identity", original_identity)

            def exchange_personal(**_kwargs):
                return {
                    "sub": "personal-user",
                    "account_id": "personal-account",
                    "access_token": "personal-access",
                    "expires_in": 120,
                }

            personal = store.create_pkce_record(
                state="personal-state",
                redirect_uri="http://localhost:1455/auth/callback",
                scopes=["openid"],
                code_verifier="D" * 64,
            )
            app_module.auth_code_exchanger = exchange_personal
            app_module.api_auth_callback(code="code-1", state=personal.state)

            self.assertEqual(
                app_module.current_chat_identity(),
                ("personal-user", "personal-account"),
            )
            app_module.active_chat_identity = None
            self.assertEqual(
                app_module.current_chat_identity(),
                ("personal-user", "personal-account"),
            )

            def exchange_school(**_kwargs):
                return {
                    "sub": "school-user",
                    "chatgpt-account-id": "school-account",
                    "access_token": "school-access",
                    "expires_in": 120,
                }

            school = store.create_pkce_record(
                state="school-state",
                redirect_uri="http://localhost:1455/auth/callback",
                scopes=["openid"],
                code_verifier="E" * 64,
            )
            app_module.auth_code_exchanger = exchange_school
            app_module.api_auth_callback(code="code-2", state=school.state)

            self.assertEqual(
                app_module.current_chat_identity(),
                ("school-user", "school-account"),
            )

    def test_resolve_chat_identity_accepts_hyphenated_chatgpt_account_id(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FilePkceTokenStore(Path(tempdir) / "tokens.json")
            store.save_token_record(
                subject="stored-user",
                account_id="stored-account",
                access_token="access-1",
                expires_in_seconds=120,
            )
            original_store = app_module.token_store
            original_identity = app_module.active_chat_identity
            app_module.token_store = store
            app_module.active_chat_identity = None
            self.addCleanup(setattr, app_module, "token_store", original_store)
            self.addCleanup(setattr, app_module, "active_chat_identity", original_identity)

            self.assertEqual(
                app_module.resolve_chat_identity({"chatgpt-account-id": "account-abc"}),
                ("chatgpt-user", "account-abc"),
            )

    def test_auth_callback_listener_exchanges_token_and_returns_close_script(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FilePkceTokenStore(Path(tempdir) / "tokens.json")
            record = store.create_pkce_record(
                state="state-1",
                redirect_uri="http://localhost:1455/auth/callback",
                scopes=["openid"],
                code_verifier="B" * 64,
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

            response = app_module.auth_callback_listener(code="code-1", state=record.state)

            self.assertEqual(response.status_code, 200)
            body = response.body.decode("utf-8")
            self.assertIn("window.opener.location.assign", body)
            self.assertIn("window.close()", body)
            self.assertIn("window.location.replace", body)
            self.assertEqual(captured["code"], "code-1")
            self.assertEqual(captured["code_verifier"], "B" * 64)
            self.assertEqual(
                captured["redirect_uri"],
                "http://localhost:1455/auth/callback",
            )
            stored = store.get_token_record("user-123")
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(stored.access_token, "access-1")

    def test_api_auth_callback_surfaces_exchange_failures_to_frontend(self) -> None:
        with TemporaryDirectory() as tempdir:
            store = FilePkceTokenStore(Path(tempdir) / "tokens.json")
            record = store.create_pkce_record(
                state="state-1",
                redirect_uri="http://localhost:1455/auth/callback",
                scopes=["openid"],
                code_verifier="C" * 64,
            )

            def exchange(**_kwargs):
                raise RuntimeError("account login failed")

            original_store = app_module.token_store
            original_exchange = app_module.auth_code_exchanger
            app_module.token_store = store
            app_module.auth_code_exchanger = exchange
            self.addCleanup(setattr, app_module, "token_store", original_store)
            self.addCleanup(setattr, app_module, "auth_code_exchanger", original_exchange)

            response = app_module.api_auth_callback(code="code-1", state=record.state)

        self.assertEqual(response.status_code, 303)
        self.assertIn("auth_error=account+login+failed", response.headers["location"])

    def test_api_chat_stream_compacts_messages_and_proxies_sse_events(self) -> None:
        class FakeChatClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"hello"}',
                        event_id="evt-1",
                    )
                ]

        client = FakeChatClient()
        original_client = app_module.chat_network_client
        app_module.chat_network_client = client
        self.addCleanup(setattr, app_module, "chat_network_client", original_client)

        with patch.dict(os.environ, {"DIRECTPASS_CHAT_MAX_CHARS": "180"}):
            response = app_module.api_chat_stream(
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "messages": [
                        {"role": "system", "content": "System rules stay."},
                        {"role": "user", "content": "first old context " * 20},
                        {"role": "assistant", "content": "first old answer " * 20},
                        {"role": "user", "content": "old context " * 20},
                        {"role": "assistant", "content": "old answer " * 20},
                        {"role": "user", "content": "latest request"},
                    ],
                }
            )
            if hasattr(response.body_iterator, "__aiter__"):
                lines = asyncio.run(collect_async_lines(response.body_iterator))
            else:
                lines = list(response.body_iterator)

        self.assertEqual(response.media_type, "text/event-stream")
        self.assertEqual(client.calls[0]["subject"], "user-123")
        self.assertEqual(client.calls[0]["account_id"], "account-1")
        payload = client.calls[0]["payload"]
        self.assertIsInstance(payload["input"], list)
        self.assertNotIn("id", payload["input"][0])
        self.assertEqual(payload["input"][0]["content"][0]["type"], "input_text")
        self.assertEqual(payload["input"][0]["content"][0]["text"], "latest request")
        self.assertIn("instructions", payload)
        self.assertIn("tools", payload)
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertTrue(payload["parallel_tool_calls"])
        self.assertFalse(payload["store"])
        self.assertTrue(payload["stream"])
        self.assertIn("event: response.output_text.delta\n", lines)
        self.assertIn('data: {"delta":"hello"}\n', lines)

    def test_chat_session_routes_are_registered_for_frontend_requests(self) -> None:
        route_paths = {getattr(route, "path", None) for route in app.routes}

        self.assertIn("/api/chat/sessions", route_paths)
        self.assertIn("/api/chat/sessions/{session_id}", route_paths)
        self.assertIn("/api/chat/sessions/{session_id}/stream", route_paths)
        self.assertIn("/api/memory", route_paths)
        self.assertIn("/api/memory/{memory_id}", route_paths)

    def test_chat_sessions_default_to_current_logged_in_identity(self) -> None:
        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            original_identity = app_module.active_chat_identity
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            app_module.chat_store = store
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            self.addCleanup(setattr, app_module, "active_chat_identity", original_identity)

            app_module.set_current_chat_identity("personal-user", None)
            personal = app_module.api_create_chat_session({"title": "Personal chat"})
            personal_list = app_module.api_list_chat_sessions()

            app_module.set_current_chat_identity("school-user", None)
            school_list = app_module.api_list_chat_sessions()
            school = app_module.api_create_chat_session({"title": "School chat"})

            app_module.set_current_chat_identity("personal-user", None)
            personal_list_again = app_module.api_list_chat_sessions()

        self.assertEqual(personal["subject"], "personal-user")
        self.assertEqual([session["id"] for session in personal_list["sessions"]], [personal["id"]])
        self.assertEqual(school_list["sessions"], [])
        self.assertEqual(school["subject"], "school-user")
        self.assertEqual(
            [session["id"] for session in personal_list_again["sessions"]],
            [personal["id"]],
        )

    def test_session_stream_persists_user_and_assistant_messages(self) -> None:
        class FakeChatClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"saved reply"}',
                        event_id="evt-1",
                    )
                ]

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            original_client = app_module.chat_network_client
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            client = FakeChatClient()
            app_module.chat_store = store
            app_module.chat_network_client = client
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            self.addCleanup(setattr, app_module, "chat_network_client", original_client)

            session = app_module.api_create_chat_session(
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "title": "Debug chat",
                }
            )
            response = app_module.api_chat_session_stream(
                session["id"],
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "message": "Hellow is this working?",
                },
            )
            if hasattr(response.body_iterator, "__aiter__"):
                lines = asyncio.run(collect_async_lines(response.body_iterator))
            else:
                lines = list(response.body_iterator)
            detail = app_module.api_get_chat_session(
                session["id"],
                subject="user-123",
                account_id="account-1",
            )

        self.assertEqual(client.calls[0]["subject"], "user-123")
        self.assertEqual(client.calls[0]["account_id"], "account-1")
        self.assertIn('data: {"delta":"saved reply"}\n', lines)
        self.assertEqual(
            [(message["role"], message["content"]) for message in detail["messages"]],
            [
                ("user", "Hellow is this working?"),
                ("assistant", "saved reply"),
            ],
        )

    def test_session_stream_does_not_persist_duplicate_adjacent_user_message(self) -> None:
        class FakeChatClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"single reply"}',
                    )
                ]

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            original_client = app_module.chat_network_client
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            client = FakeChatClient()
            app_module.chat_store = store
            app_module.chat_network_client = client
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            self.addCleanup(setattr, app_module, "chat_network_client", original_client)

            session = app_module.api_create_chat_session(
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "title": "Duplicate guard",
                }
            )
            store.append_message(session["id"], role="user", content="same prompt")

            response = app_module.api_chat_session_stream(
                session["id"],
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "message": "same prompt",
                },
            )
            if hasattr(response.body_iterator, "__aiter__"):
                asyncio.run(collect_async_lines(response.body_iterator))
            else:
                list(response.body_iterator)
            detail = app_module.api_get_chat_session(
                session["id"],
                subject="user-123",
                account_id="account-1",
            )

        self.assertEqual(
            [(message["role"], message["content"]) for message in detail["messages"]],
            [
                ("user", "same prompt"),
                ("assistant", "single reply"),
            ],
        )

    def test_session_stream_ignores_full_text_done_event_when_persisting_assistant(self) -> None:
        class FakeChatClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"type":"response.output_text.delta","delta":"single reply"}',
                    ),
                    SseEvent(
                        event="response.output_text.done",
                        data='{"type":"response.output_text.done","text":"single reply"}',
                    ),
                ]

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            original_client = app_module.chat_network_client
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            client = FakeChatClient()
            app_module.chat_store = store
            app_module.chat_network_client = client
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            self.addCleanup(setattr, app_module, "chat_network_client", original_client)

            session = app_module.api_create_chat_session(
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "title": "Done event guard",
                }
            )
            response = app_module.api_chat_session_stream(
                session["id"],
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "message": "test done event",
                },
            )
            if hasattr(response.body_iterator, "__aiter__"):
                asyncio.run(collect_async_lines(response.body_iterator))
            else:
                list(response.body_iterator)
            detail = app_module.api_get_chat_session(
                session["id"],
                subject="user-123",
                account_id="account-1",
            )

        self.assertEqual(detail["messages"][-1]["role"], "assistant")
        self.assertEqual(detail["messages"][-1]["content"], "single reply")

    def test_session_stream_retries_with_manual_history_after_previous_response_id_rejection(self) -> None:
        class FallbackChatClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                payload = kwargs["payload"]
                if "previous_response_id" in payload:
                    raise CodexAPIError(400, '{"detail":"Unsupported parameter: previous_response_id"}')
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"session fallback reply"}',
                    )
                ]

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            original_client = app_module.chat_network_client
            original_support = dict(app_module.chat_previous_response_support)
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            client = FallbackChatClient()
            app_module.chat_store = store
            app_module.chat_network_client = client
            app_module.chat_previous_response_support.clear()
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            self.addCleanup(setattr, app_module, "chat_network_client", original_client)
            self.addCleanup(self.restore_previous_response_support, original_support)

            session = app_module.api_create_chat_session(
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "title": "Fallback session",
                }
            )
            store.append_message(session["id"], role="user", content="first question")
            store.append_message(session["id"], role="assistant", content="first answer")
            response = app_module.api_chat_session_stream(
                session["id"],
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "message": "second question",
                    "previous_response_id": "resp_123",
                },
            )
            if hasattr(response.body_iterator, "__aiter__"):
                lines = asyncio.run(collect_async_lines(response.body_iterator))
            else:
                lines = list(response.body_iterator)
            detail = app_module.api_get_chat_session(
                session["id"],
                subject="user-123",
                account_id="account-1",
            )

        self.assertEqual(len(client.calls), 2)
        self.assertIn("previous_response_id", client.calls[0]["payload"])
        self.assertNotIn("previous_response_id", client.calls[1]["payload"])
        self.assertEqual(
            [item["role"] for item in client.calls[1]["payload"]["input"]],
            ["user", "assistant", "user"],
        )
        self.assertIn('data: {"delta":"session fallback reply"}\n', lines)
        self.assertFalse(app_module.previous_response_id_supported("user-123", "account-1"))
        self.assertEqual(detail["messages"][-1]["role"], "assistant")
        self.assertEqual(detail["messages"][-1]["content"], "session fallback reply")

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

    def test_api_skills_lists_poc_skills(self) -> None:
        original_store = app_module.skill_store
        app_module.skill_store = LocalSkillStore(app_module.SKILL_ROOT)
        self.addCleanup(setattr, app_module, "skill_store", original_store)

        listed = app_module.api_list_skills()

        skill_ids = [skill["id"] for skill in listed["skills"]]
        self.assertIn("poc-strategy-planner", skill_ids)
        self.assertIn("poc-deck-outline", skill_ids)

    def test_task_provider_builds_mode_specific_payload_for_chatgpt_connector(self) -> None:
        class FakeNetworkClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"task reply"}',
                    )
                ]

        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(
                mode="code",
                prompt="Implement durable tasks",
                context={
                    "subject": "user-123",
                    "account_id": "account-1",
                    "previous_response_id": "resp_previous",
                },
            )
            client = FakeNetworkClient()
            provider = app_module.ChatGptTaskProvider(client)

            events = list(provider.stream_task(task))

        self.assertEqual(events[0].event, "response.output_text.delta")
        self.assertEqual(client.calls[0]["subject"], "user-123")
        self.assertEqual(client.calls[0]["account_id"], "account-1")
        payload = client.calls[0]["payload"]
        self.assertIn("DirectPass Code", payload["instructions"])
        self.assertIn("durable code-generation task", payload["input"][0]["content"][0]["text"])
        self.assertEqual(payload["previous_response_id"], "resp_previous")
        self.assertNotIn("tools", payload)
        self.assertNotIn("tool_choice", payload)

    def test_task_provider_retries_without_previous_response_id_when_unsupported(self) -> None:
        class FakeNetworkClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                if len(self.calls) == 1:
                    raise CodexAPIError(400, '{"detail":"Unsupported parameter: previous_response_id"}')
                return [SseEvent(event="response.output_text.delta", data='{"delta":"ok"}')]

        with TemporaryDirectory() as tempdir:
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(
                mode="research",
                prompt="Retry without previous response",
                context={"previous_response_id": "resp_old"},
            )
            client = FakeNetworkClient()

            events = list(app_module.ChatGptTaskProvider(client).stream_task(task))

        self.assertEqual(events[0].data, '{"delta":"ok"}')
        self.assertEqual(client.calls[0]["payload"]["previous_response_id"], "resp_old")
        self.assertNotIn("previous_response_id", client.calls[1]["payload"])

    def test_task_with_skill_id_injects_skill_instructions(self) -> None:
        with TemporaryDirectory() as tempdir:
            skill_dir = Path(tempdir) / "project-status"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text("# Project Status\n\nUse status sections.", encoding="utf-8")
            original_store = app_module.skill_store
            app_module.skill_store = LocalSkillStore(tempdir)
            self.addCleanup(setattr, app_module, "skill_store", original_store)
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            task = store.create_task(
                mode="research",
                prompt="Summarize the repo",
                context={"skill_id": "project-status"},
            )

            payload = app_module.task_request_payload(task)

        self.assertIn("DirectPass Research", payload["instructions"])
        self.assertIn("Skill instructions (project-status)", payload["instructions"])
        self.assertIn("Use status sections", payload["instructions"])
        self.assertNotIn("tools", payload)
        self.assertNotIn("tool_choice", payload)

    def test_task_apis_create_list_detail_cancel_and_stream_events(self) -> None:
        class FakeWorker:
            def __init__(self) -> None:
                self.submitted = []

            def submit(self, task_id: str) -> None:
                self.submitted.append(task_id)

        with TemporaryDirectory() as tempdir:
            original_store = app_module.task_store
            original_worker = app_module.task_worker
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            worker = FakeWorker()
            app_module.task_store = store
            app_module.task_worker = worker
            self.addCleanup(setattr, app_module, "task_store", original_store)
            self.addCleanup(setattr, app_module, "task_worker", original_worker)

            created = app_module.api_create_task(
                {
                    "mode": "research",
                    "prompt": "Research long-running tasks",
                    "subject": "user-123",
                    "account_id": "account-1",
                }
            )
            listed = app_module.api_list_tasks()
            detail = app_module.api_get_task(created["id"])
            cancelled = app_module.api_cancel_task(created["id"])
            response = app_module.api_task_events(created["id"])
            if hasattr(response.body_iterator, "__aiter__"):
                lines = asyncio.run(collect_async_lines(response.body_iterator))
            else:
                lines = list(response.body_iterator)

        self.assertEqual(worker.submitted, [created["id"]])
        self.assertEqual(created["mode"], "research")
        self.assertEqual(created["status"], "queued")
        self.assertEqual(listed["tasks"][0]["id"], created["id"])
        self.assertEqual(detail["context"]["subject"], "user-123")
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(response.media_type, "text/event-stream")
        self.assertIn("event: task.queued\n", lines)
        self.assertIn("event: task.cancelled\n", lines)

    def test_task_create_uses_poc_deck_outline_and_rejects_unknown_skill(self) -> None:
        class FakeWorker:
            def submit(self, task_id: str) -> None:
                pass

        with TemporaryDirectory() as tempdir:
            original_store = app_module.task_store
            original_worker = app_module.task_worker
            original_skills = app_module.skill_store
            app_module.task_store = FileTaskStore(Path(tempdir) / "tasks.json")
            app_module.task_worker = FakeWorker()
            app_module.skill_store = LocalSkillStore(app_module.SKILL_ROOT)
            self.addCleanup(setattr, app_module, "task_store", original_store)
            self.addCleanup(setattr, app_module, "task_worker", original_worker)
            self.addCleanup(setattr, app_module, "skill_store", original_skills)

            created = app_module.api_create_task(
                {
                    "mode": "research",
                    "prompt": "Create a deck outline",
                    "skill_id": "poc-deck-outline",
                }
            )
            with self.assertRaises(app_module.HTTPException) as raised:
                app_module.api_create_task(
                    {"mode": "research", "prompt": "Status", "skill_id": "missing"}
                )

        self.assertEqual(created["context"]["skill_id"], "poc-deck-outline")
        self.assertEqual(raised.exception.status_code, 400)

    def test_task_creation_defaults_to_current_logged_in_identity(self) -> None:
        class FakeWorker:
            def submit(self, task_id: str) -> None:
                pass

        with TemporaryDirectory() as tempdir:
            original_store = app_module.task_store
            original_worker = app_module.task_worker
            original_identity = app_module.active_chat_identity
            app_module.task_store = FileTaskStore(Path(tempdir) / "tasks.json")
            app_module.task_worker = FakeWorker()
            self.addCleanup(setattr, app_module, "task_store", original_store)
            self.addCleanup(setattr, app_module, "task_worker", original_worker)
            self.addCleanup(setattr, app_module, "active_chat_identity", original_identity)

            app_module.set_current_chat_identity("personal-user", "account-1")
            created = app_module.api_create_task(
                {"mode": "research", "prompt": "Research long-running tasks"}
            )

        self.assertEqual(created["context"]["subject"], "personal-user")
        self.assertEqual(created["context"]["account_id"], "account-1")

    def test_task_artifact_api_returns_markdown(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            original_artifact_dir = app_module.ARTIFACT_DIR
            app_module.ARTIFACT_DIR = root / "artifacts"
            self.addCleanup(setattr, app_module, "ARTIFACT_DIR", original_artifact_dir)
            artifact = app_module.ARTIFACT_DIR / "task_123" / "result.md"
            planner_artifact = app_module.ARTIFACT_DIR / "task_456" / "poc-strategy-report.md"
            deck_artifact = app_module.ARTIFACT_DIR / "task_789" / "deck-outline.md"
            artifact.parent.mkdir(parents=True)
            planner_artifact.parent.mkdir(parents=True)
            deck_artifact.parent.mkdir(parents=True)
            artifact.write_text("# Task Result\n\nhello", encoding="utf-8")
            planner_artifact.write_text("# POC Strategy Report", encoding="utf-8")
            deck_artifact.write_text("# POC Deck Outline", encoding="utf-8")

            response = app_module.api_get_task_artifact("task_123")
            planner_response = app_module.api_get_task_artifact("task_456")
            deck_response = app_module.api_get_task_artifact("task_789")

        self.assertEqual(response.media_type, "text/markdown")
        self.assertEqual(response.body.decode("utf-8"), "# Task Result\n\nhello")
        self.assertEqual(planner_response.body.decode("utf-8"), "# POC Strategy Report")
        self.assertEqual(deck_response.body.decode("utf-8"), "# POC Deck Outline")

    def test_delete_task_api_removes_terminal_task_and_artifact(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            original_store = app_module.task_store
            original_artifact_dir = app_module.ARTIFACT_DIR
            store = FileTaskStore(root / "tasks.json")
            app_module.task_store = store
            app_module.ARTIFACT_DIR = root / "artifacts"
            self.addCleanup(setattr, app_module, "task_store", original_store)
            self.addCleanup(setattr, app_module, "ARTIFACT_DIR", original_artifact_dir)
            task = store.create_task(mode="research", prompt="Delete me")
            store.update_task(task.id, status="completed")
            artifact = app_module.ARTIFACT_DIR / task.id / "result.md"
            artifact.parent.mkdir(parents=True)
            artifact.write_text("done", encoding="utf-8")

            deleted = app_module.api_delete_task(task.id)

        self.assertEqual(deleted, {"deleted": True, "task_id": task.id})
        self.assertIsNone(store.get_task(task.id))
        self.assertFalse(artifact.exists())

    def test_delete_task_api_rejects_running_task(self) -> None:
        with TemporaryDirectory() as tempdir:
            original_store = app_module.task_store
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            app_module.task_store = store
            self.addCleanup(setattr, app_module, "task_store", original_store)
            task = store.create_task(mode="research", prompt="Keep me")

            with self.assertRaises(app_module.HTTPException) as raised:
                app_module.api_delete_task(task.id)
            still_present = store.get_task(task.id)

        self.assertEqual(raised.exception.status_code, 409)
        self.assertIsNotNone(still_present)

    def test_retry_api_requeues_failed_task_and_submits_worker(self) -> None:
        class FakeWorker:
            def __init__(self) -> None:
                self.submitted = []

            def submit(self, task_id: str) -> None:
                self.submitted.append(task_id)

        with TemporaryDirectory() as tempdir:
            original_store = app_module.task_store
            original_worker = app_module.task_worker
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            worker = FakeWorker()
            app_module.task_store = store
            app_module.task_worker = worker
            self.addCleanup(setattr, app_module, "task_store", original_store)
            self.addCleanup(setattr, app_module, "task_worker", original_worker)
            task = store.create_task(mode="research", prompt="Retry me")
            store.update_task(task.id, status="failed", error="provider unavailable")

            retried = app_module.api_retry_task(task.id)
            rejected = app_module.api_retry_task(task.id)

        self.assertEqual(retried["status"], "queued")
        self.assertIsNone(retried["error"])
        self.assertEqual(worker.submitted, [task.id])
        self.assertEqual(rejected["error"], "task is not failed")

    def test_recover_durable_tasks_submits_recoverable_tasks(self) -> None:
        class FakeWorker:
            def __init__(self) -> None:
                self.submitted = []

            def submit(self, task_id: str) -> None:
                self.submitted.append(task_id)

        with TemporaryDirectory() as tempdir:
            original_store = app_module.task_store
            original_worker = app_module.task_worker
            store = FileTaskStore(Path(tempdir) / "tasks.json")
            worker = FakeWorker()
            app_module.task_store = store
            app_module.task_worker = worker
            self.addCleanup(setattr, app_module, "task_store", original_store)
            self.addCleanup(setattr, app_module, "task_worker", original_worker)
            queued = store.create_task(mode="research", prompt="Queued")
            running = store.create_task(mode="code", prompt="Running")
            waiting = store.create_task(mode="code", prompt="Waiting")
            store.update_task(running.id, status="running")
            store.update_task(waiting.id, status="waiting_for_approval")

            recovered = app_module.recover_durable_tasks()
            recovered_running = store.get_task(running.id)

        self.assertCountEqual(recovered, (queued.id, running.id))
        self.assertCountEqual(worker.submitted, [queued.id, running.id])
        assert recovered_running is not None
        self.assertEqual(recovered_running.status, "queued")
        self.assertIn("task.recovered", [event.type for event in recovered_running.events])

    def test_chat_stream_retries_with_manual_history_after_previous_response_id_rejection(self) -> None:
        class FallbackChatClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                payload = kwargs["payload"]
                if "previous_response_id" in payload:
                    raise CodexAPIError(400, '{"error":"Unsupported parameter: previous_response_id"}')
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"fallback reply"}',
                    )
                ]

        client = FallbackChatClient()
        original_client = app_module.chat_network_client
        original_support = dict(app_module.chat_previous_response_support)
        app_module.chat_network_client = client
        app_module.chat_previous_response_support.clear()
        self.addCleanup(setattr, app_module, "chat_network_client", original_client)
        self.addCleanup(self.restore_previous_response_support, original_support)

        response = app_module.api_chat_stream(
            {
                "subject": "user-123",
                "account_id": "account-1",
                "message": "second question",
                "previous_response_id": "resp_123",
                "messages": [
                    {"role": "user", "content": "first question"},
                    {"role": "assistant", "content": "first answer"},
                    {"role": "user", "content": "second question"},
                ],
            }
        )
        if hasattr(response.body_iterator, "__aiter__"):
            lines = asyncio.run(collect_async_lines(response.body_iterator))
        else:
            lines = list(response.body_iterator)

        self.assertEqual(len(client.calls), 2)
        self.assertIn("previous_response_id", client.calls[0]["payload"])
        self.assertNotIn("previous_response_id", client.calls[1]["payload"])
        self.assertEqual(
            [item["role"] for item in client.calls[1]["payload"]["input"]],
            ["user", "assistant", "user"],
        )
        self.assertTrue(
            all("id" not in item for item in client.calls[1]["payload"]["input"])
        )
        self.assertEqual(
            [item["content"][0]["type"] for item in client.calls[1]["payload"]["input"]],
            ["input_text", "output_text", "input_text"],
        )
        self.assertIn('data: {"delta":"fallback reply"}\n', lines)
        self.assertFalse(app_module.previous_response_id_supported("user-123", "account-1"))

        second_response = app_module.api_chat_stream(
            {
                "subject": "user-123",
                "account_id": "account-1",
                "message": "third question",
                "previous_response_id": "resp_456",
                "messages": [
                    {"role": "user", "content": "first question"},
                    {"role": "assistant", "content": "first answer"},
                    {"role": "user", "content": "second question"},
                    {"role": "assistant", "content": "fallback reply"},
                    {"role": "user", "content": "third question"},
                ],
            }
        )
        if hasattr(second_response.body_iterator, "__aiter__"):
            asyncio.run(collect_async_lines(second_response.body_iterator))
        else:
            list(second_response.body_iterator)

        self.assertEqual(len(client.calls), 3)
        self.assertNotIn("previous_response_id", client.calls[2]["payload"])

    @patch("agent_harness.app.recover_durable_tasks")
    @patch("agent_harness.app.uvicorn.Server")
    def test_lifespan_recovers_tasks_without_starting_auth_listener(
        self,
        mock_server_class,
        mock_recover,
    ) -> None:
        from agent_harness.app import lifespan

        async def run_lifespan():
            async with lifespan(app):
                pass

        asyncio.run(run_lifespan())

        mock_server_class.assert_not_called()
        mock_recover.assert_called_once()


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


async def collect_async_lines(iterator) -> list[str]:
    return [line async for line in iterator]


if __name__ == "__main__":
    unittest.main()
