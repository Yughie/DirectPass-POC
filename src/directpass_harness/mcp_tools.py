from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


JsonObject = dict[str, Any]


class ToolValidationError(Exception):
    """Raised when a proposed tool call cannot be safely accepted."""


@dataclass(frozen=True)
class ToolCallProposal:
    call_id: str
    name: str
    arguments: JsonObject
    approved: bool = False


@dataclass(frozen=True)
class ToolCallResult:
    call_id: str
    name: str
    ok: bool
    content: str
    error: str | None = None

    def to_stream_event(self) -> JsonObject:
        return {
            "event": "tool_result",
            "tool_call_id": self.call_id,
            "tool": self.name,
            "ok": self.ok,
            "content": self.content,
            "error": self.error,
        }


ToolHandler = Callable[[JsonObject], str]


class NativeMcpToolLoop:
    """Validates, pauses, executes, and returns native MCP-style tool results."""

    def __init__(self, *, workspace_root: str | Path) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self._handlers: dict[str, ToolHandler] = {
            "read_file": self._read_file,
        }
        self._pending: dict[str, ToolCallProposal] = {}

    def propose(self, payload: Mapping[str, Any]) -> ToolCallProposal:
        call_id = payload.get("id") or payload.get("call_id")
        name = payload.get("name")
        arguments = payload.get("arguments", {})
        if not isinstance(call_id, str) or not call_id:
            raise ToolValidationError("tool call id is required")
        if not isinstance(name, str) or name not in self._handlers:
            raise ToolValidationError(f"unsupported tool: {name}")
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        if not isinstance(arguments, dict):
            raise ToolValidationError("tool arguments must be an object")
        proposal = ToolCallProposal(call_id=call_id, name=name, arguments=dict(arguments))
        self._pending[proposal.call_id] = proposal
        return proposal

    def pending(self) -> tuple[ToolCallProposal, ...]:
        return tuple(self._pending.values())

    def approve(self, call_id: str) -> ToolCallProposal:
        proposal = self._pending.get(call_id)
        if proposal is None:
            raise ToolValidationError(f"unknown pending tool call: {call_id}")
        approved = ToolCallProposal(
            call_id=proposal.call_id,
            name=proposal.name,
            arguments=proposal.arguments,
            approved=True,
        )
        self._pending[call_id] = approved
        return approved

    def execute(self, call_id: str) -> ToolCallResult:
        proposal = self._pending.get(call_id)
        if proposal is None:
            raise ToolValidationError(f"unknown pending tool call: {call_id}")
        if not proposal.approved:
            raise ToolValidationError(f"tool call requires approval: {call_id}")
        try:
            content = self._handlers[proposal.name](proposal.arguments)
            return ToolCallResult(proposal.call_id, proposal.name, True, content)
        except Exception as exc:
            return ToolCallResult(proposal.call_id, proposal.name, False, "", str(exc))
        finally:
            self._pending.pop(call_id, None)

    def submit_result_to_stream(self, result: ToolCallResult) -> JsonObject:
        return result.to_stream_event()

    def _read_file(self, arguments: JsonObject) -> str:
        path_value = arguments.get("path")
        if not isinstance(path_value, str) or not path_value:
            raise ToolValidationError("read_file requires a path")
        target = (self.workspace_root / path_value).resolve()
        try:
            target.relative_to(self.workspace_root)
        except ValueError as exc:
            raise ToolValidationError("read_file path escapes workspace") from exc
        if not target.is_file():
            raise ToolValidationError(f"file not found: {path_value}")
        return target.read_text(encoding="utf-8")


def extract_tool_call_proposals(response_payload: Mapping[str, Any]) -> tuple[ToolCallProposal, ...]:
    calls = response_payload.get("tool_calls", ())
    if not isinstance(calls, list):
        raise ToolValidationError("tool_calls must be a list")
    loop = NativeMcpToolLoop(workspace_root=Path.cwd())
    return tuple(loop.propose(call) for call in calls)
