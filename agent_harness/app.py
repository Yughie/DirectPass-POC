"""FastAPI entrypoint for local harness readiness checks."""

import asyncio
import base64
import contextlib
from pathlib import Path
import json
import os
import secrets
import sys
import time
from typing import Any
from urllib import parse, request


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for import_path in (ROOT, SRC):
    import_path_value = str(import_path)
    if import_path_value not in sys.path:
        sys.path.insert(0, import_path_value)

try:
    import uvicorn
    from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import HTMLResponse
    from fastapi.responses import RedirectResponse
    from fastapi.responses import StreamingResponse
except ModuleNotFoundError:
    class _UvicornConfig:
        def __init__(self, **kwargs: Any) -> None:
            self.__dict__.update(kwargs)

    class _UvicornServer:
        def __init__(self, config: _UvicornConfig) -> None:
            self.config = config
            self.should_exit = False

        async def serve(self) -> None:
            return None

    class _UvicornModule:
        Config = _UvicornConfig
        Server = _UvicornServer

    uvicorn = _UvicornModule()

    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: str) -> None:
            self.status_code = status_code
            self.detail = detail

    class WebSocketDisconnect(Exception):
        pass

    class Response:
        def __init__(self, content: str = "", media_type: str | None = None, status_code: int = 200) -> None:
            self.body = content.encode("utf-8")
            self.media_type = media_type
            self.status_code = status_code

    class CORSMiddleware:
        pass

    class WebSocket:
        async def accept(self) -> None:
            pass

        async def send_json(self, data: dict[str, Any]) -> None:
            pass

    class RedirectResponse:
        def __init__(self, url: str, status_code: int = 307) -> None:
            self.url = url
            self.status_code = status_code
            self.headers = {"location": url}

    class HTMLResponse:
        def __init__(
            self,
            content: str,
            status_code: int = 200,
            media_type: str = "text/html",
        ) -> None:
            self.body = content.encode("utf-8")
            self.status_code = status_code
            self.media_type = media_type

    class StreamingResponse:
        def __init__(
            self,
            content: Any,
            media_type: str | None = None,
            status_code: int = 200,
        ) -> None:
            self.body_iterator = content
            self.media_type = media_type
            self.status_code = status_code

    class FastAPI:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def add_middleware(self, *_args: Any, **_kwargs: Any) -> None:
            pass

        def get(self, _path: str):
            def decorator(func):
                return func

            return decorator

        def post(self, _path: str):
            def decorator(func):
                return func

            return decorator

        def patch(self, _path: str):
            def decorator(func):
                return func

            return decorator

        def delete(self, _path: str):
            def decorator(func):
                return func

            return decorator

        def websocket(self, _path: str):
            def decorator(func):
                return func

            return decorator

from directpass_harness import (
    CodexAPIError,
    CodexResponsesConnector,
    ContextCompactor,
    ContextMessage,
    ChatPersistenceStore,
    ChatMessage,
    ChatSession,
    DirectPassNetworkClient,
    DirectPassNetworkError,
    DurableTaskWorker,
    FileTaskStore,
    FilePkceTokenStore,
    LocalSkillStore,
    ModelProvider,
    PkceStorageError,
    PinnedMemory,
    SseEvent,
    TaskRecord,
    task_to_public_dict,
)


LEGACY_SESSION_MAP = ROOT / ".agents" / "state" / "session_map.json"
SESSION_MAP = LEGACY_SESSION_MAP
RUNTIME_STATE_DIR = Path(os.environ.get("DIRECTPASS_STATE_DIR", ROOT / ".directpass" / "state"))
TOKEN_STORE = RUNTIME_STATE_DIR / "auth_tokens.json"
TASK_STORE = RUNTIME_STATE_DIR / "directpass_tasks.json"
CHAT_STORE = RUNTIME_STATE_DIR / "directpass_chat.sqlite3"
SKILL_ROOT = ROOT / ".directpass" / "skills"
ARTIFACT_DIR = RUNTIME_STATE_DIR.parent / "artifacts"
DEFAULT_AUTHORIZATION_URL = "https://auth.openai.com/oauth/authorize"
DEFAULT_TOKEN_URL = "https://auth.openai.com/oauth/token"
DEFAULT_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
DEFAULT_REDIRECT_URI = "http://localhost:1455/auth/callback"
DEFAULT_FRONTEND_URL = "http://127.0.0.1:5173/?connected=1"
DEFAULT_SCOPES = ("openid", "profile", "email", "offline_access")
DEFAULT_CHAT_SUBJECT = "chatgpt-user"
DEFAULT_CHAT_HISTORY_WINDOW = 6
CHAT_INSTRUCTIONS = (
    "You are DirectPass, a helpful assistant running in a local harness. "
    "Answer the user's prompt directly, preserve the conversation context supplied "
    "by previous_response_id, and when asked what tools are available, explain the "
    "registered local tools by name and purpose."
)
TASK_MODE_INSTRUCTIONS = {
    "research": (
        "You are DirectPass Research, a long-running research assistant in a local "
        "harness. Break the question into visible steps, reason carefully from the "
        "available context, call out limitations, and end with a concise structured "
        "report. Durable tasks cannot execute local tools yet; answer from supplied "
        "context only and state when repository inspection would be needed."
    ),
    "code": (
        "You are DirectPass Code, a code-generation assistant in a local harness. "
        "Inspect the provided request, propose a safe implementation path, describe "
        "files or commands that would be needed, and provide code-oriented guidance. "
        "Durable tasks cannot execute local tools yet; do not claim filesystem edits, "
        "file inspection, or verification were performed."
    ),
}
LOCAL_TOOL_DEFINITIONS = [
    {
        "type": "function",
        "name": "read_file",
        "description": "Read a UTF-8 text file from the current DirectPass workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path to the file to read.",
                }
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    }
]

auth_listener_app = FastAPI(title="DirectPass Auth Callback Listener", version="0.1.0")


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    recover_durable_tasks()
    try:
        yield
    finally:
        pass


app = FastAPI(title="DirectPass Agent Harness", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
token_store = FilePkceTokenStore(TOKEN_STORE)
chat_network_client = DirectPassNetworkClient(
    store=token_store,
    connector=CodexResponsesConnector(),
)
chat_store: ChatPersistenceStore | None = None
active_chat_identity: tuple[str, str | None] | None = None
chat_previous_response_support: dict[str, bool] = {}


class ChatGptTaskProvider:
    """Adapts durable task execution to the existing ChatGPT account connector."""

    def __init__(self, network_client: DirectPassNetworkClient) -> None:
        self.network_client = network_client

    def stream_task(self, task: TaskRecord):
        subject = task_subject(task)
        account_id = task_account_id(task)
        payload = task_request_payload(task)
        try:
            yield from self.network_client.stream_user_request(
                subject=subject,
                account_id=account_id,
                payload=payload,
            )
        except CodexAPIError as exc:
            if not exc.previous_response_id_unsupported or "previous_response_id" not in payload:
                raise
            payload = dict(payload)
            payload.pop("previous_response_id", None)
            yield from self.network_client.stream_user_request(
                subject=subject,
                account_id=account_id,
                payload=payload,
            )


skill_store = LocalSkillStore(SKILL_ROOT)
task_store = FileTaskStore(TASK_STORE)
task_provider: ModelProvider = ChatGptTaskProvider(chat_network_client)
task_worker = DurableTaskWorker(store=task_store, provider=task_provider, artifact_dir=ARTIFACT_DIR)


def active_chat_store() -> ChatPersistenceStore:
    global chat_store
    if chat_store is None:
        chat_store = ChatPersistenceStore(CHAT_STORE)
    return chat_store


def recover_durable_tasks() -> tuple[str, ...]:
    recovered = task_store.recover_interrupted_tasks()
    for task in recovered:
        task_worker.submit(task.id)
    return tuple(task.id for task in recovered)


class ToolMetricsHub:
    """Broadcasts step-by-step automation metrics to connected clients."""

    def __init__(self) -> None:
        self._clients: set[asyncio.Queue[dict[str, Any]]] = set()

    async def connect(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._clients.add(queue)
        await queue.put({"event": "connected", "active_task_id": read_state()["active_task_id"]})
        return queue

    def disconnect(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._clients.discard(queue)

    @property
    def has_clients(self) -> bool:
        return bool(self._clients)

    async def broadcast(self, metric: dict[str, Any]) -> None:
        payload = dict(metric)
        for queue in tuple(self._clients):
            await queue.put(payload)


metrics_hub = ToolMetricsHub()


def read_state() -> dict[str, Any]:
    return json.loads(SESSION_MAP.read_text(encoding="utf-8"))


def auth_settings() -> dict[str, str]:
    return {
        "authorization_url": os.environ.get("DIRECTPASS_AUTHORIZATION_URL", DEFAULT_AUTHORIZATION_URL),
        "token_url": os.environ.get("DIRECTPASS_TOKEN_URL", DEFAULT_TOKEN_URL),
        "client_id": os.environ.get("DIRECTPASS_CLIENT_ID", DEFAULT_CLIENT_ID),
        "redirect_uri": os.environ.get("DIRECTPASS_REDIRECT_URI", DEFAULT_REDIRECT_URI),
        "frontend_url": os.environ.get("DIRECTPASS_FRONTEND_URL", DEFAULT_FRONTEND_URL),
    }


def frontend_redirect_url(frontend_url: str, **params: str) -> str:
    parsed = parse.urlsplit(frontend_url)
    query = dict(parse.parse_qsl(parsed.query, keep_blank_values=True))
    query.update({key: value for key, value in params.items() if value is not None})
    updated = parsed._replace(query=parse.urlencode(query))
    return parse.urlunsplit(updated)


def build_authorization_url(state: str, code_challenge: str) -> str:
    settings = auth_settings()
    query = [
        ("response_type", "code"),
        ("client_id", settings["client_id"]),
        ("redirect_uri", settings["redirect_uri"]),
        ("scope", " ".join(DEFAULT_SCOPES)),
        ("id_token_add_organizations", "true"),
        ("codex_cli_simplified_flow", "true"),
        ("originator", "openclaw"),
        ("code_challenge_method", "S256"),
        ("code_challenge", code_challenge),
        ("state", state),
    ]
    return f"{settings['authorization_url']}?{parse.urlencode(query)}"


def exchange_auth_code(
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
) -> dict[str, Any]:
    settings = auth_settings()
    body = parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri,
            "client_id": settings["client_id"],
        }
    ).encode("utf-8")
    req = request.Request(
        settings["token_url"],
        data=body,
        headers={
            "accept": "application/json",
            "content-type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with request.urlopen(req, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


auth_code_exchanger = exchange_auth_code


def token_identity_payload(payload: dict[str, Any]) -> dict[str, Any]:
    claims = id_token_claims(payload.get("id_token"))
    return {**claims, **payload}


def id_token_claims(id_token: Any) -> dict[str, Any]:
    if not isinstance(id_token, str):
        return {}
    parts = id_token.split(".")
    if len(parts) < 2:
        return {}
    encoded_payload = parts[1]
    padding = "=" * (-len(encoded_payload) % 4)
    try:
        decoded = base64.urlsafe_b64decode((encoded_payload + padding).encode("ascii"))
        claims = json.loads(decoded.decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        return {}
    return claims if isinstance(claims, dict) else {}


def subject_from_token_payload(payload: dict[str, Any]) -> str:
    for key in ("subject", "sub", "account_id", "chatgpt_account_id", "chatgpt-account-id"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    return "chatgpt-user"


def account_id_from_token_payload(payload: dict[str, Any], subject: str) -> str | None:
    for key in ("chatgpt_account_id", "chatgpt-account-id", "account_id"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    return subject if subject != DEFAULT_CHAT_SUBJECT else None


def token_scopes(payload: dict[str, Any]) -> tuple[str, ...]:
    scope = payload.get("scope")
    if isinstance(scope, str):
        return tuple(sorted(part for part in scope.split() if part))
    scopes = payload.get("scopes")
    if isinstance(scopes, list):
        return tuple(sorted(str(part) for part in scopes if str(part)))
    return DEFAULT_SCOPES


def chat_subject(payload: dict[str, Any]) -> str:
    subject = payload.get("subject") or os.environ.get("DIRECTPASS_CHAT_SUBJECT")
    if isinstance(subject, str) and subject:
        return subject
    return DEFAULT_CHAT_SUBJECT


def chat_account_id(payload: dict[str, Any]) -> str | None:
    account_id = (
        payload.get("account_id")
        or payload.get("chatgpt_account_id")
        or payload.get("chatgpt-account-id")
    )
    return account_id if isinstance(account_id, str) and account_id else None


def set_current_chat_identity(subject: str, account_id: str | None) -> None:
    global active_chat_identity
    active_chat_identity = (subject, account_id)


def current_chat_identity() -> tuple[str, str | None] | None:
    if active_chat_identity is not None:
        return active_chat_identity
    record = token_store.latest_token_record()
    if record is None:
        return None
    return record.subject, record.account_id


def resolve_chat_identity(payload: dict[str, Any] | None = None) -> tuple[str, str | None]:
    if active_chat_identity is not None:
        return active_chat_identity
    payload = payload or {}
    if (
        payload.get("subject")
        or payload.get("account_id")
        or payload.get("chatgpt_account_id")
        or payload.get("chatgpt-account-id")
    ):
        return chat_subject(payload), chat_account_id(payload)
    active_identity = current_chat_identity()
    if active_identity is not None:
        return active_identity
    return chat_subject(payload), chat_account_id(payload)


def task_subject(task: TaskRecord) -> str:
    subject = task.context.get("subject") or task.context.get("chat_subject")
    return subject if isinstance(subject, str) and subject else DEFAULT_CHAT_SUBJECT


def task_account_id(task: TaskRecord) -> str | None:
    account_id = task.context.get("account_id") or task.context.get("chatgpt_account_id")
    return account_id if isinstance(account_id, str) and account_id else None


def task_request_payload(task: TaskRecord) -> dict[str, Any]:
    prompt = task_prompt(task)
    instructions = TASK_MODE_INSTRUCTIONS[task.mode]
    skill_id = task.context.get("skill_id")
    if isinstance(skill_id, str) and skill_id:
        skill = skill_store.get_skill(skill_id)
        if skill is None:
            raise ValueError(f"unknown skill_id: {skill_id}")
        instructions = f"{instructions}\n\nSkill instructions ({skill.id}):\n{skill.instructions}"
    payload: dict[str, Any] = {
        "model": "gpt-5.5",
        "instructions": instructions,
        "input": [user_input_item(prompt)],
        "stream": True,
        "store": False,
    }
    previous_response_id = task.context.get("previous_response_id")
    if isinstance(previous_response_id, str) and previous_response_id:
        payload["previous_response_id"] = previous_response_id
    return payload


def task_prompt(task: TaskRecord) -> str:
    if task.mode == "research":
        return (
            "Run this as a durable research task.\n\n"
            f"Research question:\n{task.prompt}\n\n"
            "Return: progress-aware reasoning, key findings, limitations, and next steps."
        )
    return (
        "Run this as a durable code-generation task for the local DirectPass workspace.\n\n"
        f"Request:\n{task.prompt}\n\n"
        "Return: implementation approach, files likely involved, risks, and verification plan."
    )


def compact_chat_payload(
    payload: dict[str, Any],
    *,
    previous_response_id_supported: bool = True,
) -> dict[str, Any]:
    text = latest_user_text(payload)
    previous_response_id = payload.get("previous_response_id")
    replay_messages = replay_conversation_messages(payload)
    request_payload: dict[str, Any] = {
        "model": "gpt-5.5",
        "instructions": CHAT_INSTRUCTIONS,
        "input": [user_input_item(text)],
        "tools": LOCAL_TOOL_DEFINITIONS,
        "tool_choice": "auto",
        "parallel_tool_calls": True,
        "stream": True,
        "store": False,
    }
    if (
        isinstance(previous_response_id, str)
        and previous_response_id
        and previous_response_id_supported
    ):
        request_payload["previous_response_id"] = previous_response_id
    elif not previous_response_id_supported and replay_messages:
        request_payload["input"] = [
            conversation_input_item(message.role, message.content) for message in replay_messages
        ]
    return request_payload


def latest_user_text(payload: dict[str, Any]) -> str:
    raw_messages = payload.get("messages")

    if isinstance(raw_messages, list) and raw_messages:
        for message in reversed(raw_messages):
            if not isinstance(message, dict) or message.get("role") != "user":
                continue
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content

    text = payload.get("message") or payload.get("text") or ""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("message/text must not be empty")
    return text


def user_input_item(text: str) -> dict[str, Any]:
    return conversation_input_item("user", text)


def conversation_input_item(role: str, text: str) -> dict[str, Any]:
    content_type = "output_text" if role == "assistant" else "input_text"
    return {
        "type": "message",
        "role": role,
        "content": [
            {
                "type": content_type,
                "text": text,
            }
        ],
    }


def replay_conversation_messages(payload: dict[str, Any]) -> tuple[ContextMessage, ...]:
    raw_messages = payload.get("messages")
    if not isinstance(raw_messages, list):
        return ()

    filtered: list[ContextMessage] = []
    for raw_message in raw_messages:
        if not isinstance(raw_message, dict):
            continue
        if raw_message.get("include_in_history") is False:
            continue
        role = raw_message.get("role")
        content = raw_message.get("content")
        if role not in {"user", "assistant"}:
            continue
        if not isinstance(content, str) or not content.strip():
            continue
        filtered.append(ContextMessage(role=role, content=content.strip()))

    if len(filtered) <= 1:
        return tuple(filtered)

    window = chat_history_window()
    if window > 0:
        filtered = filtered[-window:]

    max_chars = chat_history_max_chars()
    if max_chars is None:
        return tuple(filtered)

    compactor = ContextCompactor(
        max_chars=max_chars,
        preserve_recent=min(window, len(filtered)),
    )
    compacted = compactor.compact(filtered)
    return compacted.messages


def chat_history_window() -> int:
    value = os.environ.get("DIRECTPASS_CHAT_HISTORY_WINDOW")
    if value is None:
        return DEFAULT_CHAT_HISTORY_WINDOW
    try:
        return max(1, int(value))
    except ValueError:
        return DEFAULT_CHAT_HISTORY_WINDOW


def chat_history_max_chars() -> int | None:
    value = os.environ.get("DIRECTPASS_CHAT_MAX_CHARS")
    if value is None:
        return None
    try:
        max_chars = int(value)
    except ValueError:
        return None
    return max_chars if max_chars > 0 else None


def previous_response_support_key(subject: str, account_id: str | None) -> str:
    return f"{subject}:{account_id or ''}"


def previous_response_id_supported(subject: str, account_id: str | None) -> bool:
    return chat_previous_response_support.get(previous_response_support_key(subject, account_id), True)


def set_previous_response_id_supported(subject: str, account_id: str | None, supported: bool) -> None:
    chat_previous_response_support[previous_response_support_key(subject, account_id)] = supported


def should_retry_without_previous_response_id(exc: Exception, payload: dict[str, Any]) -> bool:
    previous_response_id = payload.get("previous_response_id")
    if not isinstance(previous_response_id, str) or not previous_response_id:
        return False
    return isinstance(exc, CodexAPIError) and exc.previous_response_id_unsupported


def session_to_public_dict(session: ChatSession) -> dict[str, Any]:
    return {
        "id": session.id,
        "subject": session.subject,
        "account_id": session.account_id,
        "title": session.title,
        "status": session.status,
        "memory_enabled": session.memory_enabled,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
    }


def message_to_public_dict(message: ChatMessage) -> dict[str, Any]:
    return {
        "id": message.id,
        "session_id": message.session_id,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
    }


def memory_to_public_dict(memory: PinnedMemory) -> dict[str, Any]:
    return {
        "id": memory.id,
        "subject": memory.subject,
        "account_id": memory.account_id,
        "content": memory.content,
        "status": memory.status,
        "created_at": memory.created_at,
        "updated_at": memory.updated_at,
    }


def assistant_delta_from_event(event: SseEvent) -> str:
    try:
        payload = json.loads(event.data)
    except json.JSONDecodeError:
        return ""
    if (
        event.event != "response.output_text.delta"
        and payload.get("type") != "response.output_text.delta"
    ):
        return ""
    delta = payload.get("delta")
    if isinstance(delta, str):
        return delta
    return ""


def session_stream_payload(
    payload: dict[str, Any],
    messages: tuple[ChatMessage, ...],
    memories: tuple[PinnedMemory, ...],
    *,
    previous_response_id_supported: bool = True,
) -> dict[str, Any]:
    history = [
        {"role": message.role, "content": message.content}
        for message in messages
        if message.role in {"user", "assistant"}
    ]
    request_payload = dict(payload)
    request_payload["messages"] = history
    compacted = compact_chat_payload(
        request_payload,
        previous_response_id_supported=previous_response_id_supported,
    )
    active_memories = [memory.content for memory in memories if memory.status == "active"]
    if active_memories:
        compacted["instructions"] = (
            f"{compacted['instructions']}\n\n"
            "Pinned memories for this account:\n"
            + "\n".join(f"- {memory}" for memory in active_memories)
        )
    return compacted


def should_append_user_message(messages: tuple[ChatMessage, ...], user_text: str) -> bool:
    if not messages:
        return True
    last = messages[-1]
    return last.role != "user" or last.content != user_text

def sse_response_lines(event: SseEvent) -> list[str]:
    lines = []
    if event.event_id:
        lines.append(f"id: {event.event_id}\n")
    if event.event:
        lines.append(f"event: {event.event}\n")
    for data_line in event.data.splitlines() or [""]:
        lines.append(f"data: {data_line}\n")
    lines.append("\n")
    return lines


def chat_stream_lines(payload: dict[str, Any]) -> Any:
    subject, account_id = resolve_chat_identity(payload)
    supports_previous_response = previous_response_id_supported(subject, account_id)
    request_payload = compact_chat_payload(
        payload,
        previous_response_id_supported=supports_previous_response,
    )
    try:
        for event in chat_network_client.stream_user_request(
            subject=subject,
            account_id=account_id,
            payload=request_payload,
        ):
            yield from sse_response_lines(event)
    except (CodexAPIError, DirectPassNetworkError, ValueError) as exc:
        if should_retry_without_previous_response_id(exc, payload):
            set_previous_response_id_supported(subject, account_id, False)
            fallback_payload = compact_chat_payload(
                payload,
                previous_response_id_supported=False,
            )
            try:
                for event in chat_network_client.stream_user_request(
                    subject=subject,
                    account_id=account_id,
                    payload=fallback_payload,
                ):
                    yield from sse_response_lines(event)
                return
            except (CodexAPIError, DirectPassNetworkError, ValueError) as retry_exc:
                exc = retry_exc
        error = SseEvent(
            event="error",
            data=json.dumps({"error": str(exc)}, separators=(",", ":")),
        )
        yield from sse_response_lines(error)


def chat_session_stream_lines(session_id: str, payload: dict[str, Any]) -> Any:
    subject, account_id = resolve_chat_identity(payload)
    store = active_chat_store()
    session = store.get_session(session_id, subject=subject, account_id=account_id)
    if session is None:
        error = SseEvent(
            event="error",
            data=json.dumps({"error": "session not found"}, separators=(",", ":")),
        )
        yield from sse_response_lines(error)
        return

    user_text = latest_user_text(payload)
    messages = store.list_messages(session_id)
    if should_append_user_message(messages, user_text):
        store.append_message(session_id, role="user", content=user_text)
        messages = store.list_messages(session_id)
    memories = (
        store.list_memories(subject=subject, account_id=account_id)
        if session.memory_enabled
        else ()
    )
    supports_previous_response = previous_response_id_supported(subject, account_id)
    request_payload = session_stream_payload(
        payload,
        messages,
        memories,
        previous_response_id_supported=supports_previous_response,
    )
    assistant_parts: list[str] = []
    try:
        for event in chat_network_client.stream_user_request(
            subject=subject,
            account_id=account_id,
            payload=request_payload,
        ):
            assistant_parts.append(assistant_delta_from_event(event))
            yield from sse_response_lines(event)
    except (CodexAPIError, DirectPassNetworkError, ValueError) as exc:
        if should_retry_without_previous_response_id(exc, payload):
            set_previous_response_id_supported(subject, account_id, False)
            fallback_payload = session_stream_payload(
                payload,
                messages,
                memories,
                previous_response_id_supported=False,
            )
            assistant_parts = []
            try:
                for event in chat_network_client.stream_user_request(
                    subject=subject,
                    account_id=account_id,
                    payload=fallback_payload,
                ):
                    assistant_parts.append(assistant_delta_from_event(event))
                    yield from sse_response_lines(event)
            except (CodexAPIError, DirectPassNetworkError, ValueError) as retry_exc:
                exc = retry_exc
            else:
                exc = None
        if exc is None:
            pass
        else:
            error = SseEvent(
                event="error",
                data=json.dumps({"error": str(exc)}, separators=(",", ":")),
            )
            yield from sse_response_lines(error)
            return

    assistant_text = "".join(assistant_parts).strip()
    if assistant_text:
        store.append_message(session_id, role="assistant", content=assistant_text)


def auth_completion_html(target_url: str, *, error: str | None = None) -> str:
    payload = {
        "targetUrl": target_url,
        "error": error,
    }
    serialized = json.dumps(payload, separators=(",", ":"))
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>DirectPass Connected</title>
</head>
<body>
  <p>Authentication complete. You can close this window.</p>
  <script>
    const result = {serialized};
    const url = new URL(result.targetUrl);
    if (result.error) {{
      url.searchParams.set("auth_error", result.error);
    }} else {{
      url.searchParams.set("connected", "1");
    }}
    if (window.opener && !window.opener.closed) {{
      window.opener.location.assign(url.toString());
    }}
    window.close();
    window.location.replace(url.toString());
  </script>
</body>
</html>"""


from agent_harness.routes import register_routes


register_routes(sys.modules[__name__])
