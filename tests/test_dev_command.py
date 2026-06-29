from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DevCommandTest(unittest.TestCase):
    def test_make_dev_launches_backend_and_frontend_with_local_env(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

        self.assertIn("PYTHONPATH=src $(PYTHON) -m uvicorn", makefile)
        self.assertIn("--host 127.0.0.1 --port 8000", makefile)
        self.assertNotIn("agent_harness.app:auth_listener_app", makefile)
        self.assertNotIn("--host 127.0.0.1 --port 1455", makefile)
        self.assertIn("cd frontend && VITE_API_ORIGIN=http://127.0.0.1:8000", makefile)
        self.assertIn("npm run dev -- --port 5173", makefile)
        self.assertIn("wait", makefile)

    def test_make_bat_dev_launches_backend_and_frontend_with_local_env(self) -> None:
        make_bat = (ROOT / "make.bat").read_text(encoding="utf-8")

        self.assertIn('set "PYTHONPATH=src;%PYTHONPATH%"', make_bat)
        self.assertIn('set "VITE_API_ORIGIN=http://127.0.0.1:8000"', make_bat)
        self.assertIn('start "DirectPass Backend"', make_bat)
        self.assertIn("--host 127.0.0.1 --port 8000", make_bat)
        self.assertNotIn('start "DirectPass Auth Listener"', make_bat)
        self.assertNotIn("agent_harness.app:auth_listener_app", make_bat)
        self.assertNotIn("--host 127.0.0.1 --port 1455", make_bat)
        self.assertIn('start "DirectPass Frontend"', make_bat)
        self.assertIn("cd /d frontend", make_bat)
        self.assertIn("set VITE_API_ORIGIN=http://127.0.0.1:8000", make_bat)
        self.assertIn("npm run dev -- --port 5173", make_bat)


if __name__ == "__main__":
    unittest.main()
