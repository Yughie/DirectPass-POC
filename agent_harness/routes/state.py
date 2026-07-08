"""Health and state routes."""


def register(runtime) -> None:
    @runtime.app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @runtime.app.get("/state")
    def state() -> dict:
        return runtime.read_state()

    @runtime.app.get("/api/state")
    def api_state() -> dict[str, runtime.Any]:
        return runtime.read_state()

    runtime.health = health
    runtime.state = state
    runtime.api_state = api_state
