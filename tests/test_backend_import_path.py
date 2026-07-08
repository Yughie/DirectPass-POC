import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BackendImportPathTest(unittest.TestCase):
    def test_app_imports_with_repo_command_pythonpath(self) -> None:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "src")

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import agent_harness.app as app; "
                    "assert callable(app.api_auth_start); "
                    "assert callable(app.api_auth_callback); "
                    "print('ok')"
                ),
            ],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)

    def test_backend_routes_are_registered_by_domain_modules(self) -> None:
        route_dir = ROOT / "agent_harness" / "routes"
        expected = {
            "__init__.py",
            "auth.py",
            "chat.py",
            "memory.py",
            "state.py",
            "stream.py",
            "tasks.py",
        }

        self.assertTrue(route_dir.is_dir())
        self.assertTrue(expected.issubset({path.name for path in route_dir.iterdir()}))

        app_source = (ROOT / "agent_harness" / "app.py").read_text(encoding="utf-8")
        self.assertIn("register_routes", app_source)
        self.assertNotIn('@app.get("/api/auth/start")', app_source)
        self.assertNotIn('@app.post("/api/chat/sessions")', app_source)
        self.assertNotIn('@app.post("/api/tasks")', app_source)


if __name__ == "__main__":
    unittest.main()
