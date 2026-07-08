from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DevCommandTest(unittest.TestCase):
    def test_ai_docs_match_user_task_driven_operating_guide(self) -> None:
        readme_ai = (ROOT / "README.ai.md").read_text(encoding="utf-8")

        self.assertIn("user-requested task", readme_ai)
        self.assertIn("AGENTS.md", readme_ai)
        self.assertNotIn("single active task recorded in `.agents/state/session_map.json`", readme_ai)
        self.assertNotIn(".agents/skills/verify_task/run.py", readme_ai)

    def test_makefile_uses_uv_project_commands(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

        self.assertIn("UV ?= uv", makefile)
        self.assertIn("UV_CACHE_DIR ?= .uv-cache", makefile)
        self.assertIn("$(UV_CMD) sync --group dev", makefile)
        self.assertIn("UV_CACHE_DIR=$(UV_CACHE_DIR) $(UV)", makefile)
        self.assertIn('PYTHONPATH=src $(UV_RUN_CMD) python -m unittest discover', makefile)
        self.assertIn('PYTHONPATH=src $(UV_RUN_CMD) python -m uvicorn', makefile)
        self.assertIn("frontend-build:", makefile)
        self.assertIn("cd frontend && npm run build", makefile)
        self.assertIn("check: test frontend-build", makefile)
        self.assertNotIn(".agents/skills/verify_task/run.py", makefile)
        self.assertIn("uv is required. Install it, then run 'make setup'.", makefile)
        self.assertIn("Project environment missing. Run 'make setup' first.", makefile)
        self.assertNotIn("PYTHON ?= python", makefile)
        self.assertIn("--host 127.0.0.1 --port 8000", makefile)
        self.assertIn("agent_harness.app:auth_listener_app", makefile)
        self.assertIn("--host localhost --port 1455", makefile)
        self.assertIn("cd frontend && VITE_API_ORIGIN=http://127.0.0.1:8000", makefile)
        self.assertIn("npm run dev -- --port 5173", makefile)
        self.assertIn("wait", makefile)

    def test_make_bat_uses_uv_project_commands(self) -> None:
        make_bat = (ROOT / "make.bat").read_text(encoding="utf-8")

        self.assertIn('if "%UV%"=="" set "UV=uv"', make_bat)
        self.assertIn('if "%UV_CACHE_DIR%"=="" set "UV_CACHE_DIR=.uv-cache"', make_bat)
        self.assertIn('"%UV%" sync --group dev', make_bat)
        self.assertIn('set "PYTHONPATH=src;%PYTHONPATH%"', make_bat)
        self.assertIn('"%UV%" run --locked --no-sync python -m unittest discover', make_bat)
        self.assertIn('if "%TARGET%"=="frontend-build" goto frontend_build', make_bat)
        self.assertIn("call npm run build", make_bat)
        self.assertIn('call "%~f0" test', make_bat)
        self.assertIn('call "%~f0" frontend-build', make_bat)
        self.assertNotIn(".agents\\skills\\verify_task\\run.py", make_bat)
        self.assertIn('uv is required. Install it, then run "make.bat setup".', make_bat)
        self.assertIn('Project environment missing. Run "make.bat setup" first.', make_bat)
        self.assertIn('set "VITE_API_ORIGIN=http://127.0.0.1:8000"', make_bat)
        self.assertIn('start "DirectPass Backend"', make_bat)
        self.assertIn('call ""%UV%"" run --locked --no-sync python -m uvicorn', make_bat)
        self.assertIn("--host 127.0.0.1 --port 8000", make_bat)
        self.assertIn('start "DirectPass Auth Listener"', make_bat)
        self.assertIn("agent_harness.app:auth_listener_app", make_bat)
        self.assertIn("--host localhost --port 1455", make_bat)
        self.assertIn('start "DirectPass Frontend"', make_bat)
        self.assertIn("cd /d frontend", make_bat)
        self.assertIn("set VITE_API_ORIGIN=http://127.0.0.1:8000", make_bat)
        self.assertIn("npm run dev -- --port 5173", make_bat)

    def test_legacy_verifier_does_not_stage_or_commit(self) -> None:
        verifier = (ROOT / ".agents" / "skills" / "verify_task" / "run.py").read_text(
            encoding="utf-8"
        )

        self.assertNotIn('"git", "add"', verifier)
        self.assertNotIn('"git", "commit"', verifier)
        self.assertIn("Verification only", verifier)


if __name__ == "__main__":
    unittest.main()
