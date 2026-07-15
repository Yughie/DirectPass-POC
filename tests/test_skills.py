from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from directpass_harness.skills import LocalSkillStore


class SkillLoaderTest(unittest.TestCase):
    def test_loads_skill_md_from_folders(self) -> None:
        with TemporaryDirectory() as tempdir:
            skill_dir = Path(tempdir) / "project-status"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(
                "# Project Status\n\nWrite a short status report.",
                encoding="utf-8",
            )

            skills = LocalSkillStore(tempdir).list_skills()
            skill = LocalSkillStore(tempdir).get_skill("project-status")

        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0].id, "project-status")
        self.assertEqual(skills[0].title, "Project Status")
        assert skill is not None
        self.assertIn("short status", skill.instructions)


if __name__ == "__main__":
    unittest.main()
