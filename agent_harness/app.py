"""FastAPI entrypoint for local harness readiness checks."""

import asyncio
from pathlib import Path
import json
from typing import Any

try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware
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


ROOT = Path(__file__).resolve().parents[1]
SESSION_MAP = ROOT / ".agents" / "state" / "session_map.json"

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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/state")
def state() -> dict:
    return read_state()


@app.get("/api/state")
def api_state() -> dict[str, Any]:
    return read_state()


@app.websocket("/api/stream")
async def api_stream(websocket: WebSocket) -> None:
    await websocket.accept()
    queue = await metrics_hub.connect()
    try:
        while True:
            await websocket.send_json(await queue.get())
    except WebSocketDisconnect:
        metrics_hub.disconnect(queue)
