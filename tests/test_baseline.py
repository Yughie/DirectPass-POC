import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SessionMapBaselineTest(unittest.TestCase):
    def test_session_map_initializes_wip_one(self) -> None:
        session_map = json.loads((ROOT / ".agents" / "state" / "session_map.json").read_text())

        activated = [task for task in session_map["tasks"] if task["status"] == "activated"]

        self.assertEqual(session_map["active_task_id"], "F01")
        self.assertEqual(len(activated), 1)
        self.assertEqual(activated[0]["id"], "F01")


if __name__ == "__main__":
    unittest.main()
