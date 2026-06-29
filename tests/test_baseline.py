import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SessionMapBaselineTest(unittest.TestCase):
    def test_session_map_initializes_wip_one(self) -> None:
        session_map = json.loads((ROOT / ".agents" / "state" / "session_map.json").read_text())

        activated = [task for task in session_map["tasks"] if task["status"] == "activated"]

        if session_map["active_task_id"] is None:
            self.assertTrue(all(task["status"] == "completed" for task in session_map["tasks"]))
            return

        self.assertEqual(len(activated), 1)
        self.assertEqual(session_map["active_task_id"], activated[0]["id"])

    def test_session_map_is_compact_scheduler(self) -> None:
        session_map = json.loads((ROOT / ".agents" / "state" / "session_map.json").read_text())

        seen = set()
        for task in session_map["tasks"]:
            self.assertEqual(
                set(task).difference({"id", "status", "task_ref", "last_verified_at"}),
                set(),
            )
            self.assertNotIn(task["id"], seen)
            seen.add(task["id"])
            self.assertTrue((ROOT / task["task_ref"]).exists())

    def test_active_task_hot_brief_matches_scheduler(self) -> None:
        session_map = json.loads((ROOT / ".agents" / "state" / "session_map.json").read_text())
        active_task = json.loads((ROOT / ".agents" / "state" / "active_task.json").read_text())

        self.assertEqual(active_task["active_task_id"], session_map["active_task_id"])
        if session_map["active_task_id"] is None:
            self.assertIsNone(active_task["task"])
        else:
            self.assertEqual(active_task["task"]["id"], session_map["active_task_id"])


if __name__ == "__main__":
    unittest.main()
