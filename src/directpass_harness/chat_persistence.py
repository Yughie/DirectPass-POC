"""SQLite-backed chat sessions and pinned memories."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from collections.abc import Iterator
from pathlib import Path
import secrets
import sqlite3
from time import time


@dataclass(frozen=True)
class ChatSession:
    id: str
    subject: str
    account_id: str | None
    title: str
    status: str
    memory_enabled: bool
    created_at: float
    updated_at: float


@dataclass(frozen=True)
class ChatMessage:
    id: str
    session_id: str
    role: str
    content: str
    created_at: float


@dataclass(frozen=True)
class PinnedMemory:
    id: str
    subject: str
    account_id: str | None
    content: str
    status: str
    created_at: float
    updated_at: float


class ChatPersistenceStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def create_session(
        self,
        *,
        subject: str,
        account_id: str | None,
        title: str = "New chat",
        memory_enabled: bool = True,
    ) -> ChatSession:
        now = time()
        session = ChatSession(
            id=f"chat_{secrets.token_urlsafe(12)}",
            subject=subject,
            account_id=account_id,
            title=title or "New chat",
            status="active",
            memory_enabled=memory_enabled,
            created_at=now,
            updated_at=now,
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO chat_sessions (
                    id, subject, account_id, title, status, memory_enabled, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.id,
                    session.subject,
                    session.account_id,
                    session.title,
                    session.status,
                    1 if session.memory_enabled else 0,
                    session.created_at,
                    session.updated_at,
                ),
            )
        return session

    def list_sessions(self, *, subject: str, account_id: str | None) -> tuple[ChatSession, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM chat_sessions
                WHERE subject = ? AND account_id IS ?
                ORDER BY updated_at DESC
                """,
                (subject, account_id),
            ).fetchall()
        return tuple(_session_from_row(row) for row in rows)

    def get_session(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> ChatSession | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM chat_sessions
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (session_id, subject, account_id),
            ).fetchone()
        return _session_from_row(row) if row is not None else None

    def update_session(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
        title: str | None = None,
        memory_enabled: bool | None = None,
        status: str | None = None,
    ) -> ChatSession | None:
        current = self.get_session(session_id, subject=subject, account_id=account_id)
        if current is None:
            return None
        updated = ChatSession(
            id=current.id,
            subject=current.subject,
            account_id=current.account_id,
            title=title if title is not None else current.title,
            status=status if status is not None else current.status,
            memory_enabled=memory_enabled if memory_enabled is not None else current.memory_enabled,
            created_at=current.created_at,
            updated_at=time(),
        )
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE chat_sessions
                SET title = ?, status = ?, memory_enabled = ?, updated_at = ?
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (
                    updated.title,
                    updated.status,
                    1 if updated.memory_enabled else 0,
                    updated.updated_at,
                    updated.id,
                    updated.subject,
                    updated.account_id,
                ),
            )
        return updated

    def delete_session_forever(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> bool:
        with self._connect() as connection:
            result = connection.execute(
                "DELETE FROM chat_sessions WHERE id = ? AND subject = ? AND account_id IS ?",
                (session_id, subject, account_id),
            )
        return result.rowcount > 0

    def append_message(self, session_id: str, *, role: str, content: str) -> ChatMessage:
        now = time()
        message = ChatMessage(
            id=f"msg_{secrets.token_urlsafe(12)}",
            session_id=session_id,
            role=role,
            content=content,
            created_at=now,
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO chat_messages (id, session_id, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (message.id, message.session_id, message.role, message.content, message.created_at),
            )
            connection.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
        return message

    def list_messages(self, session_id: str) -> tuple[ChatMessage, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at ASC",
                (session_id,),
            ).fetchall()
        return tuple(_message_from_row(row) for row in rows)

    def create_memory(
        self,
        *,
        subject: str,
        account_id: str | None,
        content: str,
    ) -> PinnedMemory:
        now = time()
        memory = PinnedMemory(
            id=f"mem_{secrets.token_urlsafe(12)}",
            subject=subject,
            account_id=account_id,
            content=content,
            status="active",
            created_at=now,
            updated_at=now,
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO pinned_memories (
                    id, subject, account_id, content, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory.id,
                    memory.subject,
                    memory.account_id,
                    memory.content,
                    memory.status,
                    memory.created_at,
                    memory.updated_at,
                ),
            )
        return memory

    def list_memories(self, *, subject: str, account_id: str | None) -> tuple[PinnedMemory, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM pinned_memories
                WHERE subject = ? AND account_id IS ?
                ORDER BY updated_at DESC
                """,
                (subject, account_id),
            ).fetchall()
        return tuple(_memory_from_row(row) for row in rows)

    def update_memory(
        self,
        memory_id: str,
        *,
        subject: str,
        account_id: str | None,
        content: str | None = None,
        status: str | None = None,
    ) -> PinnedMemory | None:
        current = self._get_memory(memory_id, subject=subject, account_id=account_id)
        if current is None:
            return None
        updated = PinnedMemory(
            id=current.id,
            subject=current.subject,
            account_id=current.account_id,
            content=content if content is not None else current.content,
            status=status if status is not None else current.status,
            created_at=current.created_at,
            updated_at=time(),
        )
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE pinned_memories
                SET content = ?, status = ?, updated_at = ?
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (
                    updated.content,
                    updated.status,
                    updated.updated_at,
                    updated.id,
                    updated.subject,
                    updated.account_id,
                ),
            )
        return updated

    def delete_memory_forever(
        self,
        memory_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> bool:
        with self._connect() as connection:
            result = connection.execute(
                "DELETE FROM pinned_memories WHERE id = ? AND subject = ? AND account_id IS ?",
                (memory_id, subject, account_id),
            )
        return result.rowcount > 0

    def _get_memory(
        self,
        memory_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> PinnedMemory | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM pinned_memories
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (memory_id, subject, account_id),
            ).fetchone()
        return _memory_from_row(row) if row is not None else None

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id TEXT PRIMARY KEY,
                    subject TEXT NOT NULL,
                    account_id TEXT,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    memory_enabled INTEGER NOT NULL CHECK (memory_enabled IN (0, 1)),
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_messages (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pinned_memories (
                    id TEXT PRIMARY KEY,
                    subject TEXT NOT NULL,
                    account_id TEXT,
                    content TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chat_sessions_owner_updated
                    ON chat_sessions(subject, account_id, updated_at);
                CREATE INDEX IF NOT EXISTS idx_chat_messages_session_created
                    ON chat_messages(session_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_pinned_memories_owner_updated
                    ON pinned_memories(subject, account_id, updated_at);
                """
            )


def _session_from_row(row: sqlite3.Row) -> ChatSession:
    return ChatSession(
        id=row["id"],
        subject=row["subject"],
        account_id=row["account_id"],
        title=row["title"],
        status=row["status"],
        memory_enabled=bool(row["memory_enabled"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _message_from_row(row: sqlite3.Row) -> ChatMessage:
    return ChatMessage(
        id=row["id"],
        session_id=row["session_id"],
        role=row["role"],
        content=row["content"],
        created_at=row["created_at"],
    )


def _memory_from_row(row: sqlite3.Row) -> PinnedMemory:
    return PinnedMemory(
        id=row["id"],
        subject=row["subject"],
        account_id=row["account_id"],
        content=row["content"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
