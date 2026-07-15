"""Local skill routes."""


def register(runtime) -> None:
    @runtime.app.get("/api/skills")
    def api_list_skills() -> dict[str, runtime.Any]:
        return {"skills": [skill.to_dict() for skill in runtime.skill_store.list_skills()]}

    runtime.api_list_skills = api_list_skills
