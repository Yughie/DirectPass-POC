from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class UvBootstrapTest(unittest.TestCase):
    def test_python_version_file_pins_project_line(self) -> None:
        pinned = (ROOT / ".python-version").read_text(encoding="utf-8").strip()

        self.assertEqual(pinned, "3.11")

    def test_pyproject_declares_uv_dev_group(self) -> None:
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

        self.assertIn("[dependency-groups]", pyproject)
        self.assertIn("dev = []", pyproject)

    def test_readme_documents_uv_bootstrap_and_locked_commands(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("Install [`uv`](https://docs.astral.sh/uv/)", readme)
        self.assertIn("make setup", readme)
        self.assertIn("uv.lock", readme)
        self.assertIn("PYTHONPATH=src uv run --locked --no-sync python -m uvicorn", readme)
        self.assertIn("PYTHONPATH=src uv run --locked --no-sync python .agents/skills/verify_task/run.py", readme)
        self.assertIn("repo-local `.venv`", readme)


if __name__ == "__main__":
    unittest.main()
