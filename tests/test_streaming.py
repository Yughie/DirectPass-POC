from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP_JSX = ROOT / "frontend" / "src" / "App.jsx"


class StreamingUiTest(unittest.TestCase):
    def test_frontend_tracks_completed_response_id_and_replays_filtered_history(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")

        self.assertIn("previousResponseId", source)
        self.assertIn("extractCompletedResponseId", source)
        self.assertIn("includeInHistory: false", source)
        self.assertIn(".filter((message) => message.includeInHistory !== false)", source)
        self.assertIn('payload.event !== "response.output_text.delta"', source)
        self.assertIn('payload.type !== "response.output_text.delta"', source)
        self.assertIn('payload.event !== "response.completed"', source)
        self.assertIn("setPreviousResponseId(responseId)", source)
        self.assertIn("previous_response_id: previousResponseId", source)
        self.assertNotIn('payload.event === "connected"', source)

    def test_frontend_appends_streaming_delta_text_without_spacing_mutation(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")
        self.assertIn("content: `${last.content}${text}`", source)
        self.assertNotIn('last.content.endsWith(".")', source)


if __name__ == "__main__":
    unittest.main()
