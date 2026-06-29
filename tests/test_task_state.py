import importlib.util
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
VERIFY_DIR = ROOT / ".agents" / "skills" / "verify_task"
if str(VERIFY_DIR) not in sys.path:
    sys.path.insert(0, str(VERIFY_DIR))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


task_state = load_module("task_state_for_tests", VERIFY_DIR / "task_state.py")
verify_task = load_module("verify_task_for_tests", VERIFY_DIR / "verify_task.py")


class TaskStateTest(unittest.TestCase):
    def test_checkpoint_paths_use_allowed_paths_and_exclude_auth_tokens(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            write_fixture(root)
            session = task_state.load_session(root)

            paths = task_state.task_checkpoint_paths(session, root)

        self.assertIn("src/example.py", paths)
        self.assertIn(".agents/tasks/T01.json", paths)
        self.assertIn(".agents/state/session_map.json", paths)
        self.assertIn(".agents/state/active_task.json", paths)
        self.assertNotIn(".agents/state/auth_tokens.json", paths)
        self.assertNotIn(".", paths)

    def test_complete_active_task_updates_scheduler_task_file_and_hot_brief(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            write_fixture(root)
            session = task_state.load_session(root)

            task_state.complete_active_task(session, root)
            task_state.write_session(session, root)

            scheduler = task_state.load_session(root)
            task_file = json.loads((root / ".agents/tasks/T01.json").read_text())
            hot_brief = json.loads((root / ".agents/state/active_task.json").read_text())

        self.assertIsNone(scheduler["active_task_id"])
        self.assertEqual(scheduler["tasks"][0]["status"], "completed")
        self.assertIsNotNone(scheduler["tasks"][0]["last_verified_at"])
        self.assertEqual(task_file["status"], "completed")
        self.assertEqual(task_file["last_verified_at"], scheduler["tasks"][0]["last_verified_at"])
        self.assertEqual(hot_brief, {"active_task_id": None, "task": None})

    def test_verify_task_loads_command_from_task_ref(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            write_fixture(root, verification_command="echo task-ref-ok")
            original_root = verify_task.ROOT
            original_feedback = verify_task.FEEDBACK_DIR
            verify_task.ROOT = root
            verify_task.FEEDBACK_DIR = root / ".agents/feedback"
            self.addCleanup(setattr, verify_task, "ROOT", original_root)
            self.addCleanup(setattr, verify_task, "FEEDBACK_DIR", original_feedback)

            result = verify_task.verify(None)

            scheduler = task_state.load_session(root)
            task_file = json.loads((root / ".agents/tasks/T01.json").read_text())

        self.assertEqual(result, 0)
        self.assertEqual(scheduler["tasks"][0]["status"], "completed")
        self.assertEqual(task_file["status"], "completed")


def write_fixture(root: Path, verification_command: str = "echo ok") -> None:
    (root / ".agents/state").mkdir(parents=True)
    (root / ".agents/tasks").mkdir(parents=True)
    (root / ".agents/feedback").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src/example.py").write_text("print('ok')\n", encoding="utf-8")
    task = {
        "id": "T01",
        "title": "Temporary task",
        "status": "activated",
        "goal": "Exercise task-ref verification.",
        "requirements": ["Use the task file verification command."],
        "allowed_paths": ["src/example.py", ".agents/state/auth_tokens.json"],
        "verification_command": verification_command,
        "acceptance_criteria": ["Verifier exits cleanly."],
        "notes": [],
    }
    session = {
        "active_task_id": "T01",
        "verified_completion_rate": 0.0,
        "tasks": [
            {
                "id": "T01",
                "status": "activated",
                "task_ref": ".agents/tasks/T01.json",
            }
        ],
    }
    (root / ".agents/tasks/T01.json").write_text(json.dumps(task, indent=2) + "\n", encoding="utf-8")
    (root / ".agents/state/session_map.json").write_text(
        json.dumps(session, indent=2) + "\n",
        encoding="utf-8",
    )
    (root / ".agents/state/active_task.json").write_text(
        json.dumps({"active_task_id": "T01", "task": task}, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    unittest.main()
