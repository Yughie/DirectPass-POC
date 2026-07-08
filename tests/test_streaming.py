from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP_JSX = ROOT / "frontend" / "src" / "App.jsx"


class StreamingUiTest(unittest.TestCase):
    def test_frontend_tracks_completed_response_id_for_session_streams(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")

        self.assertIn("previousResponseId", source)
        self.assertIn("extractCompletedResponseId", source)
        self.assertIn("includeInHistory: false", source)
        self.assertIn('payload.event !== "response.output_text.delta"', source)
        self.assertIn('payload.type !== "response.output_text.delta"', source)
        self.assertIn('payload.event !== "response.completed"', source)
        self.assertIn("setPreviousResponseId(responseId)", source)
        self.assertIn("previous_response_id: previousResponseId", source)
        self.assertNotIn('payload.event === "connected"', source)

    def test_frontend_posts_messages_to_selected_session_stream(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")

        self.assertIn("selectedSessionId", source)
        self.assertIn("fetch(`${apiOrigin}/api/chat/sessions/${sessionId}/stream`", source)
        self.assertIn("loadSessionDetail", source)
        self.assertIn("setSelectedSessionId(session.id)", source)

    def test_frontend_blocks_duplicate_chat_submits_before_state_updates(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")

        self.assertIn("useRef", source)
        self.assertIn("submitInFlightRef", source)
        self.assertIn("submitInFlightRef.current = true", source)
        self.assertIn("submitInFlightRef.current = false", source)

    def test_frontend_resets_stale_request_state_when_switching_sessions(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")

        self.assertIn("resetRequestState", source)
        self.assertIn("loadSessionDetail(sessionId, { resetState = true } = {})", source)
        self.assertIn("if (resetState) {\n      resetRequestState();\n    }", source)
        self.assertIn("createChatSession({ resetState = true } = {})", source)
        self.assertIn('createChatSession({ resetState: false })', source)

    def test_frontend_reads_session_stream_incrementally(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")

        self.assertIn("readSsePayloads(response, (payload) => {", source)
        self.assertIn("response.body.getReader()", source)
        self.assertNotIn("const text = await response.text()", source)

    def test_frontend_appends_streaming_delta_text_without_spacing_mutation(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")
        self.assertIn("content: `${last.content}${text}`", source)
        self.assertNotIn('last.content.endsWith(".")', source)


if __name__ == "__main__":
    unittest.main()
