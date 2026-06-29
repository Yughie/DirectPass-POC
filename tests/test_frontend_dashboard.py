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

    def test_dashboard_reads_state_and_streams_runner_logs(self) -> None:
        app_source = (FRONTEND / "src" / "App.jsx").read_text(encoding="utf-8")

        self.assertIn('VITE_API_ORIGIN || "http://127.0.0.1:8000"', app_source)
        self.assertIn("fetch(`${apiOrigin}/api/state`)", app_source)
        self.assertIn("new WebSocket(`${streamOrigin}/api/stream`)", app_source)
        self.assertIn("verified_completion_rate", app_source)
        self.assertIn("progress-fill", app_source)
        self.assertIn("Runner stream", app_source)

    def test_dashboard_styles_define_status_progress_and_stream_regions(self) -> None:
        styles = (FRONTEND / "src" / "styles.css").read_text(encoding="utf-8")

        self.assertIn(".vcr-meter", styles)
        self.assertIn(".progress-track", styles)
        self.assertIn(".log-list", styles)


if __name__ == "__main__":
    unittest.main()
