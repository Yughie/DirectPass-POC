import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def frontend_contract_source() -> str:
    source_dir = FRONTEND / "src"
    return "\n".join(
        (source_dir / name).read_text(encoding="utf-8")
        for name in ("App.jsx", "components.jsx", "api.js")
        if (source_dir / name).exists()
    )


class FrontendDashboardTest(unittest.TestCase):
    def test_frontend_is_vite_react_application(self) -> None:
        package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
        vite_config = (FRONTEND / "vite.config.js").read_text(encoding="utf-8")

        self.assertEqual(package["scripts"]["dev"], "vite --host 127.0.0.1")
        self.assertIn("react", package["dependencies"])
        self.assertIn("vite", package["dependencies"])
        self.assertIn("tailwindcss", package["devDependencies"])
        self.assertIn("@tailwindcss/vite", package["devDependencies"])
        self.assertIn('import tailwindcss from "@tailwindcss/vite"', vite_config)
        self.assertIn("plugins: [react(), tailwindcss()]", vite_config)

    def test_login_screen_triggers_pkce_flow(self) -> None:
        app_source = frontend_contract_source()

        self.assertIn('VITE_API_ORIGIN || "http://127.0.0.1:8000"', app_source)
        self.assertIn("Login Screen", app_source)
        self.assertIn("Connect ChatGPT Account", app_source)
        self.assertIn("beginPkceFlow", app_source)
        self.assertIn("openApp", app_source)
        self.assertIn("window.location.assign(`${apiOrigin}/api/auth/start`)", app_source)
        self.assertIn("Login failed:", app_source)
        self.assertIn("initialAuthError", app_source)

    def test_chatbox_view_defines_input_and_streaming_panel(self) -> None:
        app_source = frontend_contract_source()

        self.assertIn("DirectPass application shell", app_source)
        self.assertIn("Main navigation", app_source)
        self.assertIn("navigationItems", app_source)
        self.assertIn('label: "Chat"', app_source)
        self.assertIn('label: "Tasks"', app_source)
        self.assertIn('label: "Skills"', app_source)
        self.assertIn('label: "Activity"', app_source)
        self.assertIn("handleLogout", app_source)
        self.assertIn("Logout", app_source)
        self.assertIn("Chatbox View", app_source)
        self.assertIn("Streaming text panel", app_source)
        self.assertIn("Live assistant response", app_source)
        self.assertIn('id="chat-input"', app_source)
        self.assertIn("new WebSocket(`${streamOrigin}/api/stream`)", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/chat/sessions/${sessionId}/stream`", app_source)
        self.assertIn("method: \"POST\"", app_source)
        self.assertIn("parseSsePayloads", app_source)
        self.assertIn("extractAssistantText", app_source)
        self.assertIn("appendAssistantDelta", app_source)
        self.assertIn("Message send progress", app_source)
        self.assertIn("Sending request", app_source)
        self.assertIn("Waiting for the model", app_source)
        self.assertIn("Receiving response", app_source)
        self.assertIn("Response complete", app_source)
        self.assertIn("disabled={isSending}", app_source)
        self.assertIn("SkillsPage", app_source)
        self.assertIn("ActivityPage", app_source)

    def test_chat_workspace_defines_sessions_and_memory_controls(self) -> None:
        app_source = frontend_contract_source()

        self.assertIn('id: "memory", label: "Memory"', app_source)
        self.assertIn("chatSessions", app_source)
        self.assertIn("selectedSessionId", app_source)
        self.assertIn("loadChatSessions", app_source)
        self.assertIn("createChatSession", app_source)
        self.assertIn("updateChatSession", app_source)
        self.assertIn("deleteChatSessionForever", app_source)
        self.assertIn("MemoryPage", app_source)
        self.assertIn("memoryEnabled", app_source)
        self.assertIn("Save to memory", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/chat/sessions`", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/memory`", app_source)

    def test_task_dashboard_defines_durable_task_controls(self) -> None:
        app_source = frontend_contract_source()

        self.assertIn("TaskDashboardPage", app_source)
        self.assertIn("Task dashboard", app_source)
        self.assertIn("New durable task", app_source)
        self.assertIn("Task mode selector", app_source)
        self.assertIn("Task detail", app_source)
        self.assertIn("Task events", app_source)
        self.assertIn("Event timeline", app_source)
        self.assertIn("Final answer", app_source)
        self.assertIn('"poc-strategy-planner": "poc-strategy-report.md"', app_source)
        self.assertIn('"poc-deck-outline": "deck-outline.md"', app_source)
        self.assertIn('"result.md"', app_source)
        self.assertIn("View {artifactName}", app_source)
        self.assertIn("Start task", app_source)
        self.assertIn("POC Strategy Planner", app_source)
        self.assertIn('value="poc-strategy-planner"', app_source)
        self.assertIn('value="poc-deck-outline"', app_source)
        self.assertIn("POC Deck Outline", app_source)
        self.assertIn('skill_id: taskSkillId || undefined', app_source)
        self.assertIn('mode: taskSkillId ? "research" : taskMode', app_source)
        self.assertIn("Run selected skill", app_source)
        self.assertIn("Cancel task", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/tasks`", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/tasks/${taskId}/cancel`", app_source)
        self.assertIn("method: \"POST\"", app_source)

    def test_app_uses_tailwind_for_login_chat_and_composer_regions(self) -> None:
        app_source = frontend_contract_source()
        styles = (FRONTEND / "src" / "styles.css").read_text(encoding="utf-8")

        self.assertIn('@import "tailwindcss"', styles)
        self.assertIn("const primaryButton", app_source)
        self.assertIn("const panelClass", app_source)
        self.assertIn("min-h-screen", app_source)
        self.assertIn("lg:grid-cols-[280px_minmax(0,1fr)]", app_source)
        self.assertIn("xl:grid-cols-[260px_minmax(0,1fr)_minmax(300px,380px)]", app_source)
        self.assertIn("statusPillClass", app_source)
        self.assertIn("PanelHeading", app_source)
        self.assertIn("StatusMetric", app_source)

    def test_chatbox_contents_are_scrollable_inside_panels(self) -> None:
        app_source = frontend_contract_source()

        self.assertIn("lg:h-screen", app_source)
        self.assertIn("lg:overflow-hidden", app_source)
        self.assertIn("grid min-h-0 grid-rows-[auto_minmax(0,1fr)]", app_source)
        self.assertIn("overflow-y-auto overscroll-contain", app_source)
        self.assertIn("max-h-[46vh]", app_source)
        self.assertIn("max-h-[38vh]", app_source)

    def test_frontend_is_split_into_api_helpers_and_components(self) -> None:
        frontend_src = FRONTEND / "src"
        app_source = (frontend_src / "App.jsx").read_text(encoding="utf-8")

        self.assertTrue((frontend_src / "api.js").exists())
        self.assertTrue((frontend_src / "components.jsx").exists())
        self.assertIn('from "./api"', app_source)
        self.assertIn('from "./components"', app_source)
        self.assertLess(len(app_source.splitlines()), 900)


if __name__ == "__main__":
    unittest.main()
