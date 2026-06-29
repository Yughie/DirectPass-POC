"""FastAPI entrypoint for local harness readiness checks."""

import asyncio
from pathlib import Path
import json
import os
import secrets
from typing import Any
from urllib import parse, request

try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import RedirectResponse
except ModuleNotFoundError:
    class WebSocketDisconnect(Exception):
        pass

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

    class FastAPI:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def add_middleware(self, *_args: Any, **_kwargs: Any) -> None:
            pass

        def get(self, _path: str):
            def decorator(func):
                return func

            return decorator

        def websocket(self, _path: str):
            def decorator(func):
                return func

            return decorator

from directpass_harness import FilePkceTokenStore, PkceStorageError


ROOT = Path(__file__).resolve().parents[1]
SESSION_MAP = ROOT / ".agents" / "state" / "session_map.json"
TOKEN_STORE = ROOT / ".agents" / "state" / "auth_tokens.json"
DEFAULT_AUTHORIZATION_URL = "https://auth.openai.com/oauth/authorize"
DEFAULT_TOKEN_URL = "https://auth.openai.com/oauth/token"
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8000/api/auth/callback"
DEFAULT_FRONTEND_URL = "http://127.0.0.1:5173/?connected=1"
DEFAULT_SCOPES = ("openid", "profile", "email", "offline_access")

app = FastAPI(title="DirectPass Agent Harness", version="0.1.0")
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
        "authorization_url": os.environ.get(
            "DIRECTPASS_AUTHORIZATION_URL",
            DEFAULT_AUTHORIZATION_URL,
        ),
        "token_url": os.environ.get("DIRECTPASS_TOKEN_URL", DEFAULT_TOKEN_URL),
        "client_id": os.environ.get("DIRECTPASS_CLIENT_ID", "directpass-local-client"),
        "redirect_uri": os.environ.get("DIRECTPASS_REDIRECT_URI", DEFAULT_REDIRECT_URI),
        "frontend_url": os.environ.get("DIRECTPASS_FRONTEND_URL", DEFAULT_FRONTEND_URL),
    }


def build_authorization_url(state: str, code_challenge: str) -> str:
    settings = auth_settings()
    query = {
        "response_type": "code",
        "client_id": settings["client_id"],
        "redirect_uri": settings["redirect_uri"],
        "scope": " ".join(DEFAULT_SCOPES),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    separator = "&" if parse.urlparse(settings["authorization_url"]).query else "?"
    return f"{settings['authorization_url']}{separator}{parse.urlencode(query)}"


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


def subject_from_token_payload(payload: dict[str, Any]) -> str:
    for key in ("subject", "sub", "account_id", "chatgpt_account_id", "chatgpt-account-id"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    return "chatgpt-user"


def token_scopes(payload: dict[str, Any]) -> tuple[str, ...]:
    scope = payload.get("scope")
    if isinstance(scope, str):
        return tuple(sorted(part for part in scope.split() if part))
    scopes = payload.get("scopes")
    if isinstance(scopes, list):
        return tuple(sorted(str(part) for part in scopes if str(part)))
    return DEFAULT_SCOPES


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/state")
def state() -> dict:
    return read_state()


@app.get("/api/state")
def api_state() -> dict[str, Any]:
    return read_state()


@app.get("/api/auth/start")
def api_auth_start() -> RedirectResponse:
    settings = auth_settings()
    state = secrets.token_urlsafe(24)
    record = token_store.create_pkce_record(
        state=state,
        redirect_uri=settings["redirect_uri"],
        scopes=DEFAULT_SCOPES,
    )
    return RedirectResponse(build_authorization_url(state, record.code_challenge))


@app.get("/api/auth/callback")
def api_auth_callback(code: str, state: str) -> RedirectResponse:
    settings = auth_settings()
    try:
        code_verifier = token_store.consume_pkce_verifier(state)
    except PkceStorageError as exc:
        error_url = f"{settings['frontend_url']}&auth_error={parse.quote(str(exc))}"
        return RedirectResponse(error_url, status_code=303)

    payload = auth_code_exchanger(
        code=code,
        code_verifier=code_verifier,
        redirect_uri=settings["redirect_uri"],
    )
    token_store.save_token_record(
        subject=subject_from_token_payload(payload),
        access_token=str(payload["access_token"]),
        refresh_token=payload.get("refresh_token"),
        expires_in_seconds=int(payload.get("expires_in", 3600)),
        token_type=str(payload.get("token_type", "Bearer")),
        scopes=token_scopes(payload),
    )
    return RedirectResponse(settings["frontend_url"], status_code=303)


@app.websocket("/api/stream")
async def api_stream(websocket: WebSocket) -> None:
    await websocket.accept()
    queue = await metrics_hub.connect()
    try:
        while True:
            await websocket.send_json(await queue.get())
    except WebSocketDisconnect:
        metrics_hub.disconnect(queue)
