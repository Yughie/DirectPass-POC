"""Route registration for the DirectPass FastAPI app."""

from agent_harness.routes import auth, chat, memory, skills, state, stream, tasks


def register_routes(runtime) -> None:
    state.register(runtime)
    auth.register(runtime)
    chat.register(runtime)
    memory.register(runtime)
    skills.register(runtime)
    tasks.register(runtime)
    stream.register(runtime)
