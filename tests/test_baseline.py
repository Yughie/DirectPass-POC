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


if __name__ == "__main__":
    unittest.main()
