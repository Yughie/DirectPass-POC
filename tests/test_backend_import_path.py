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


if __name__ == "__main__":
    unittest.main()
