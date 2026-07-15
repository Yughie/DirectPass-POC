from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Skill:
    id: str
    title: str
    instructions: str

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "title": self.title, "instructions": self.instructions}


class LocalSkillStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def list_skills(self) -> tuple[Skill, ...]:
        if not self.root.exists():
            return ()
        return tuple(
            skill
            for path in sorted(self.root.iterdir(), key=lambda item: item.name)
            if path.is_dir()
            for skill in [self._load(path)]
            if skill is not None
        )

    def get_skill(self, skill_id: str) -> Skill | None:
        if not skill_id or "/" in skill_id or "\\" in skill_id:
            return None
        return self._load(self.root / skill_id)

    def _load(self, folder: Path) -> Skill | None:
        path = folder / "SKILL.md"
        if not path.is_file():
            return None
        instructions = path.read_text(encoding="utf-8").strip()
        if not instructions:
            return None
        return Skill(id=folder.name, title=_title(instructions, folder.name), instructions=instructions)


def _title(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip() or fallback
    return fallback
