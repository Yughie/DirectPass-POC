"""FastAPI entrypoint for local harness readiness checks."""

from pathlib import Path
import json

from fastapi import FastAPI


ROOT = Path(__file__).resolve().parents[1]
SESSION_MAP = ROOT / ".agents" / "state" / "session_map.json"

app = FastAPI(title="DirectPass Agent Harness", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/state")
def state() -> dict:
    return json.loads(SESSION_MAP.read_text(encoding="utf-8"))
