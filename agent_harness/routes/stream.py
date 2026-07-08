"""Live metrics stream routes."""


def register(runtime) -> None:
    @runtime.app.websocket("/api/stream")
    async def api_stream(websocket: runtime.WebSocket) -> None:
        await websocket.accept()
        queue = await runtime.metrics_hub.connect()
        try:
            while True:
                await websocket.send_json(await queue.get())
        except runtime.WebSocketDisconnect:
            runtime.metrics_hub.disconnect(queue)

    runtime.api_stream = api_stream
