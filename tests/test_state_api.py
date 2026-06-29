import asyncio
import unittest

from agent_harness.app import app, metrics_hub, read_state
from agent_harness import app as app_module


class StateApiTest(unittest.TestCase):
    def test_backend_declares_cors_for_frontend_dev_server(self) -> None:
        source = app_module.Path(app_module.__file__).read_text(encoding="utf-8")

        self.assertIn("CORSMiddleware", source)
        self.assertIn("http://127.0.0.1:5173", source)
        self.assertIn("allow_methods=[\"*\"]", source)

    def test_api_state_returns_session_map(self) -> None:
        self.assertIsNotNone(app)

        self.assertEqual(app_module.api_state(), read_state())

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
