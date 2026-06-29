import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


class FrontendDashboardTest(unittest.TestCase):
    def test_frontend_is_vite_react_application(self) -> None:
        package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))

        self.assertEqual(package["scripts"]["dev"], "vite --host 127.0.0.1")
        self.assertIn("react", package["dependencies"])
        self.assertIn("vite", package["dependencies"])

    def test_login_screen_triggers_pkce_flow(self) -> None:
        app_source = (FRONTEND / "src" / "App.jsx").read_text(encoding="utf-8")

        self.assertIn('VITE_API_ORIGIN || "http://127.0.0.1:8000"', app_source)
        self.assertIn("Login Screen", app_source)
        self.assertIn("Connect ChatGPT Account", app_source)
        self.assertIn("beginPkceFlow", app_source)
        self.assertIn("window.location.assign(`${apiOrigin}/api/auth/start`)", app_source)

    def test_chatbox_view_defines_input_and_streaming_panel(self) -> None:
        app_source = (FRONTEND / "src" / "App.jsx").read_text(encoding="utf-8")

        self.assertIn("Chatbox View", app_source)
        self.assertIn("Streaming text panel", app_source)
        self.assertIn("Live assistant response", app_source)
        self.assertIn('id="chat-input"', app_source)
        self.assertIn("new WebSocket(`${streamOrigin}/api/stream`)", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/chat/stream`", app_source)
        self.assertIn("method: \"POST\"", app_source)
        self.assertIn("parseSsePayloads", app_source)
        self.assertIn("extractAssistantText", app_source)
        self.assertIn("appendAssistantDelta", app_source)

    def test_app_styles_define_login_chat_and_composer_regions(self) -> None:
        styles = (FRONTEND / "src" / "styles.css").read_text(encoding="utf-8")

        self.assertIn(".login-panel", styles)
        self.assertIn(".chat-layout", styles)
        self.assertIn(".assistant-panel", styles)
        self.assertIn(".composer", styles)


if __name__ == "__main__":
    unittest.main()
