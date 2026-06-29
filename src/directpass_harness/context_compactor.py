from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ContextMessage:
    role: str
    content: str
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return len(self.role) + len(self.content)

    @property
    def pinned(self) -> bool:
        return bool(self.metadata.get("pinned"))


@dataclass(frozen=True)
class CompactionResult:
    messages: tuple[ContextMessage, ...]
    original_chars: int
    compacted_chars: int
    omitted_count: int


RawContextMessage = ContextMessage | Mapping[str, Any]


class ContextCompactor:
    """Deterministic context reducer for chat-style message streams."""

    def __init__(
        self,
        *,
        max_chars: int,
        preserve_recent: int = 4,
        summary_budget: int = 600,
    ) -> None:
        if max_chars <= 0:
            raise ValueError("max_chars must be positive")
        if preserve_recent < 0:
            raise ValueError("preserve_recent cannot be negative")
        if summary_budget <= 0:
            raise ValueError("summary_budget must be positive")
        self.max_chars = max_chars
        self.preserve_recent = preserve_recent
        self.summary_budget = summary_budget

    def compact(self, messages: Iterable[RawContextMessage]) -> CompactionResult:
        normalized = tuple(_normalize_message(message) for message in messages)
        original_chars = _messages_size(normalized)
        if original_chars <= self.max_chars:
            return CompactionResult(normalized, original_chars, original_chars, 0)

        keep_indexes = self._keep_indexes(normalized)
        omitted = tuple(
            message for index, message in enumerate(normalized) if index not in keep_indexes
        )
        kept = [
            message for index, message in enumerate(normalized) if index in keep_indexes
        ]

        if omitted:
            insert_at = _summary_insert_index(normalized, keep_indexes)
            summary = self._summarize(omitted)
            kept.insert(insert_at, summary)

        compacted = self._trim_to_budget(tuple(kept))
        return CompactionResult(
            messages=compacted,
            original_chars=original_chars,
            compacted_chars=_messages_size(compacted),
            omitted_count=len(omitted),
        )

    def _keep_indexes(self, messages: tuple[ContextMessage, ...]) -> set[int]:
        keep: set[int] = set()
        for index, message in enumerate(messages):
            if index == 0 and message.role == "system":
                keep.add(index)
            if message.pinned:
                keep.add(index)

        if self.preserve_recent:
            start = max(0, len(messages) - self.preserve_recent)
            keep.update(range(start, len(messages)))
        return keep

    def _summarize(self, messages: tuple[ContextMessage, ...]) -> ContextMessage:
        lines = [f"Compacted {len(messages)} earlier messages:"]
        for message in messages:
            if len("\n".join(lines)) >= self.summary_budget:
                break
            excerpt = _single_line(message.content)
            lines.append(f"- {message.role}: {excerpt}")
        content = _truncate("\n".join(lines), self.summary_budget)
        return ContextMessage(
            role="system",
            content=content,
            metadata={"compacted": True, "omitted_count": len(messages)},
        )

    def _trim_to_budget(self, messages: tuple[ContextMessage, ...]) -> tuple[ContextMessage, ...]:
        compacted = list(messages)
        while len(compacted) > 1 and _messages_size(compacted) > self.max_chars:
            recent_start = max(0, len(compacted) - self.preserve_recent)
            removable = next(
                (
                    index
                    for index, message in enumerate(compacted)
                    if not message.pinned
                    and not message.metadata.get("compacted")
                    and index < recent_start
                    and not (index == 0 and message.role == "system")
                ),
                None,
            )
            if removable is None:
                break
            del compacted[removable]
        return tuple(compacted)


def _normalize_message(message: RawContextMessage) -> ContextMessage:
    if isinstance(message, ContextMessage):
        return message
    role = message.get("role")
    content = message.get("content")
    if not isinstance(role, str) or not role:
        raise ValueError("message role is required")
    if not isinstance(content, str):
        raise ValueError("message content must be a string")
    metadata = {key: value for key, value in message.items() if key not in {"role", "content"}}
    return ContextMessage(role=role, content=content, metadata=metadata)


def _summary_insert_index(messages: tuple[ContextMessage, ...], keep_indexes: set[int]) -> int:
    kept_before_summary = 0
    for index, _message in enumerate(messages):
        if index in keep_indexes:
            kept_before_summary += 1
            continue
        return kept_before_summary
    return kept_before_summary


def _messages_size(messages: Iterable[ContextMessage]) -> int:
    return sum(message.size for message in messages)


def _single_line(content: str) -> str:
    return _truncate(" ".join(content.split()), 96)


def _truncate(value: str, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    if max_chars <= 1:
        return value[:max_chars]
    return value[: max_chars - 1].rstrip() + "..."
