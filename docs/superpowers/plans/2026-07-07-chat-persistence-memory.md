# Chat Persistence And Memory Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add SQLite-backed chat sessions, durable messages, manual pinned memory, and session-aware chat streaming tied to `(subject, account_id)`.

**Architecture:** Add a focused `sqlite3` repository module for chat persistence, expose account-scoped FastAPI routes, then adapt the existing chat stream to save messages and build context from pinned memories, summaries, and recent messages. Update the React app from a single transient transcript into a session-based chat workspace with a lightweight Memory page.

**Tech Stack:** Python 3.11, FastAPI, built-in `sqlite3`, `unittest`, React 18, Vite, Tailwind CSS.

---

## File Structure

- Create `src/directpass_harness/chat_persistence.py`
  Owns SQLite schema migrations, dataclasses, account-scoped CRUD methods, context assembly helpers, and permanent deletion.
- Modify `src/directpass_harness/__init__.py`
  Exports the repository and dataclasses needed by `agent_harness/app.py` and tests.
- Modify `agent_harness/app.py`
  Adds the chat database constant, repository instance, account helper functions, REST API routes, and persistent streaming flow.
- Create `tests/test_chat_persistence.py`
  Covers schema setup, session lifecycle, message ordering, memory lifecycle, context assembly, and account isolation.
- Modify `tests/test_state_api.py`
  Covers FastAPI route behavior and persistent stream integration using a temporary SQLite database.
- Modify `tests/test_frontend_dashboard.py`
  Adds source-level assertions for the session list, Memory page, memory toggle, and new API calls.
- Modify `tests/test_streaming.py`
  Updates frontend streaming assertions from `/api/chat/stream` to session-scoped streaming.
- Modify `frontend/src/App.jsx`
  Adds session state, Memory navigation, session API calls, memory API calls, and session-scoped send handling.
- Modify `.gitignore`
  Excludes `.agents/state/*.sqlite3` and SQLite sidecar files.

## Task 1: SQLite Repository Foundation

**Files:**
- Create: `src/directpass_harness/chat_persistence.py`
- Modify: `src/directpass_harness/__init__.py`
- Test: `tests/test_chat_persistence.py`

- [ ] **Step 1: Write failing schema and session lifecycle tests**

Create `tests/test_chat_persistence.py` with:

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from directpass_harness.chat_persistence import ChatPersistenceStore


class ChatPersistenceStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.store = ChatPersistenceStore(Path(self.tempdir.name) / "chat.sqlite3")

    def test_schema_initializes_once_and_creates_default_session(self) -> None:
        self.store.initialize()
        self.store.initialize()

        session = self.store.create_session(
            subject="user-123",
            account_id="account-1",
            title=None,
        )

        self.assertEqual(session.subject, "user-123")
        self.assertEqual(session.account_id, "account-1")
        self.assertEqual(session.title, "New chat")
        self.assertEqual(session.status, "active")
        self.assertTrue(session.memory_enabled)

    def test_sessions_are_listed_only_for_matching_account(self) -> None:
        first = self.store.create_session(
            subject="user-123",
            account_id="account-1",
            title="Planning",
        )
        self.store.create_session(
            subject="user-123",
            account_id="account-2",
            title="Other workspace",
        )
        self.store.create_session(
            subject="user-456",
            account_id="account-1",
            title="Other user",
        )

        sessions = self.store.list_sessions(
            subject="user-123",
            account_id="account-1",
        )

        self.assertEqual([session.id for session in sessions], [first.id])
        self.assertEqual(sessions[0].title, "Planning")

    def test_session_lifecycle_supports_rename_archive_trash_restore_and_delete(self) -> None:
        session = self.store.create_session(
            subject="user-123",
            account_id="account-1",
            title="Initial",
        )

        renamed = self.store.update_session(
            session.id,
            subject="user-123",
            account_id="account-1",
            title="Renamed",
        )
        archived = self.store.update_session(
            session.id,
            subject="user-123",
            account_id="account-1",
            status="archived",
        )
        trashed = self.store.update_session(
            session.id,
            subject="user-123",
            account_id="account-1",
            status="trashed",
        )
        restored = self.store.update_session(
            session.id,
            subject="user-123",
            account_id="account-1",
            status="active",
        )
        deleted = self.store.delete_session_forever(
            session.id,
            subject="user-123",
            account_id="account-1",
        )

        self.assertEqual(renamed.title, "Renamed")
        self.assertEqual(archived.status, "archived")
        self.assertEqual(trashed.status, "trashed")
        self.assertEqual(restored.status, "active")
        self.assertTrue(deleted)
        self.assertIsNone(
            self.store.get_session(
                session.id,
                subject="user-123",
                account_id="account-1",
            )
        )

    def test_cross_account_session_access_returns_none(self) -> None:
        session = self.store.create_session(
            subject="user-123",
            account_id="account-1",
            title="Private",
        )

        self.assertIsNone(
            self.store.get_session(
                session.id,
                subject="user-123",
                account_id="account-2",
            )
        )
        self.assertIsNone(
            self.store.update_session(
                session.id,
                subject="user-456",
                account_id="account-1",
                title="Nope",
            )
        )
```

- [ ] **Step 2: Run the new tests and verify they fail**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_chat_persistence -v
```

Expected: FAIL with `ModuleNotFoundError` or missing `ChatPersistenceStore`.

- [ ] **Step 3: Implement schema, dataclasses, and session methods**

Create `src/directpass_harness/chat_persistence.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import secrets
import sqlite3
import time
from typing import Any, Iterable


SESSION_STATUSES = {"active", "archived", "trashed"}
MEMORY_STATUSES = {"active", "disabled", "deleted"}
MESSAGE_ROLES = {"user", "assistant"}


class ChatPersistenceError(Exception):
    """Raised when chat persistence cannot complete a safe operation."""


@dataclass(frozen=True)
class ChatSession:
    id: str
    subject: str
    account_id: str | None
    title: str
    status: str
    memory_enabled: bool
    created_at: int
    updated_at: int
    archived_at: int | None
    deleted_at: int | None


@dataclass(frozen=True)
class ChatMessage:
    id: str
    session_id: str
    role: str
    content: str
    created_at: int
    metadata: dict[str, Any]


@dataclass(frozen=True)
class SessionSummary:
    session_id: str
    summary: str
    source_message_id: str | None
    updated_at: int


@dataclass(frozen=True)
class PinnedMemory:
    id: str
    subject: str
    account_id: str | None
    content: str
    status: str
    created_at: int
    updated_at: int
    deleted_at: int | None


@dataclass(frozen=True)
class ChatContext:
    memories: tuple[PinnedMemory, ...]
    summary: SessionSummary | None
    recent_messages: tuple[ChatMessage, ...]


class ChatPersistenceStore:
    def __init__(self, path: str | Path, clock=None) -> None:
        self.path = Path(path)
        self._clock = clock or (lambda: int(time.time()))

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(SCHEMA_SQL)
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                ("0001_initial_chat_persistence", self._clock()),
            )

    def create_session(
        self,
        *,
        subject: str,
        account_id: str | None,
        title: str | None,
        memory_enabled: bool = True,
    ) -> ChatSession:
        self._validate_owner(subject)
        now = self._clock()
        session_id = _new_id("chat")
        clean_title = title.strip() if isinstance(title, str) and title.strip() else "New chat"
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO chat_sessions (
                    id, subject, account_id, title, status, memory_enabled,
                    created_at, updated_at, archived_at, deleted_at
                ) VALUES (?, ?, ?, ?, 'active', ?, ?, ?, NULL, NULL)
                """,
                (
                    session_id,
                    subject,
                    account_id,
                    clean_title,
                    1 if memory_enabled else 0,
                    now,
                    now,
                ),
            )
        session = self.get_session(session_id, subject=subject, account_id=account_id)
        assert session is not None
        return session

    def list_sessions(
        self,
        *,
        subject: str,
        account_id: str | None,
        status: str = "active",
    ) -> tuple[ChatSession, ...]:
        self._validate_owner(subject)
        if status not in SESSION_STATUSES:
            raise ValueError("invalid session status")
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM chat_sessions
                WHERE subject = ? AND account_id IS ? AND status = ?
                ORDER BY updated_at DESC, created_at DESC
                """,
                (subject, account_id, status),
            ).fetchall()
        return tuple(_session_from_row(row) for row in rows)

    def get_session(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> ChatSession | None:
        self._validate_owner(subject)
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM chat_sessions
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (session_id, subject, account_id),
            ).fetchone()
        return None if row is None else _session_from_row(row)

    def update_session(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
        title: str | None = None,
        status: str | None = None,
        memory_enabled: bool | None = None,
    ) -> ChatSession | None:
        self._validate_owner(subject)
        current = self.get_session(session_id, subject=subject, account_id=account_id)
        if current is None:
            return None
        if status is not None and status not in SESSION_STATUSES:
            raise ValueError("invalid session status")
        now = self._clock()
        next_title = current.title
        if title is not None:
            next_title = title.strip() or current.title
        next_status = status or current.status
        archived_at = now if next_status == "archived" else None
        deleted_at = now if next_status == "trashed" else None
        next_memory_enabled = current.memory_enabled if memory_enabled is None else memory_enabled
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE chat_sessions
                SET title = ?, status = ?, memory_enabled = ?, updated_at = ?,
                    archived_at = ?, deleted_at = ?
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (
                    next_title,
                    next_status,
                    1 if next_memory_enabled else 0,
                    now,
                    archived_at,
                    deleted_at,
                    session_id,
                    subject,
                    account_id,
                ),
            )
        return self.get_session(session_id, subject=subject, account_id=account_id)

    def delete_session_forever(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> bool:
        self._validate_owner(subject)
        with self._connect() as connection:
            result = connection.execute(
                """
                DELETE FROM chat_sessions
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (session_id, subject, account_id),
            )
        return result.rowcount > 0

    def _validate_owner(self, subject: str) -> None:
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("subject is required")

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    id TEXT PRIMARY KEY,
    applied_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    account_id TEXT,
    title TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'archived', 'trashed')),
    memory_enabled INTEGER NOT NULL CHECK (memory_enabled IN (0, 1)),
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    archived_at INTEGER,
    deleted_at INTEGER
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS session_summaries (
    session_id TEXT PRIMARY KEY REFERENCES chat_sessions(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    source_message_id TEXT,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS pinned_memories (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    account_id TEXT,
    content TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'disabled', 'deleted')),
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    deleted_at INTEGER
);

CREATE INDEX IF NOT EXISTS idx_chat_sessions_owner_status
ON chat_sessions(subject, account_id, status, updated_at);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session_created
ON chat_messages(session_id, created_at);

CREATE INDEX IF NOT EXISTS idx_pinned_memories_owner_status
ON pinned_memories(subject, account_id, status, updated_at);
"""


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(12)}"


def _session_from_row(row: sqlite3.Row) -> ChatSession:
    return ChatSession(
        id=str(row["id"]),
        subject=str(row["subject"]),
        account_id=row["account_id"],
        title=str(row["title"]),
        status=str(row["status"]),
        memory_enabled=bool(row["memory_enabled"]),
        created_at=int(row["created_at"]),
        updated_at=int(row["updated_at"]),
        archived_at=None if row["archived_at"] is None else int(row["archived_at"]),
        deleted_at=None if row["deleted_at"] is None else int(row["deleted_at"]),
    )
```

- [ ] **Step 4: Export persistence types**

Modify `src/directpass_harness/__init__.py`:

```python
from directpass_harness.chat_persistence import (
    ChatContext,
    ChatMessage,
    ChatPersistenceError,
    ChatPersistenceStore,
    ChatSession,
    PinnedMemory,
    SessionSummary,
)
```

Add these names to `__all__`:

```python
    "ChatContext",
    "ChatMessage",
    "ChatPersistenceError",
    "ChatPersistenceStore",
    "ChatSession",
    "PinnedMemory",
    "SessionSummary",
```

- [ ] **Step 5: Run repository tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_chat_persistence -v
```

Expected: PASS.

- [ ] **Step 6: Commit**

```powershell
git add src/directpass_harness/chat_persistence.py src/directpass_harness/__init__.py tests/test_chat_persistence.py
git commit -m "feat: add chat persistence store"
```

## Task 2: Messages, Memories, Summaries, And Context Assembly

**Files:**
- Modify: `src/directpass_harness/chat_persistence.py`
- Test: `tests/test_chat_persistence.py`

- [ ] **Step 1: Add failing tests for messages, memory lifecycle, summary, and context**

Append to `ChatPersistenceStoreTest`:

```python
    def test_messages_are_saved_in_order_and_scoped_to_owner(self) -> None:
        session = self.store.create_session(
            subject="user-123",
            account_id="account-1",
            title="Thread",
        )

        first = self.store.add_message(
            session.id,
            subject="user-123",
            account_id="account-1",
            role="user",
            content="Hello",
        )
        second = self.store.add_message(
            session.id,
            subject="user-123",
            account_id="account-1",
            role="assistant",
            content="Hi",
            metadata={"response_id": "resp_1"},
        )

        messages = self.store.list_messages(
            session.id,
            subject="user-123",
            account_id="account-1",
        )
        blocked = self.store.list_messages(
            session.id,
            subject="user-123",
            account_id="account-2",
        )

        self.assertEqual([message.id for message in messages], [first.id, second.id])
        self.assertEqual(messages[1].metadata, {"response_id": "resp_1"})
        self.assertEqual(blocked, ())

    def test_pinned_memory_lifecycle_is_account_scoped(self) -> None:
        memory = self.store.create_memory(
            subject="user-123",
            account_id="account-1",
            content="Prefers concise answers.",
        )

        edited = self.store.update_memory(
            memory.id,
            subject="user-123",
            account_id="account-1",
            content="Prefers concise implementation plans.",
        )
        disabled = self.store.update_memory(
            memory.id,
            subject="user-123",
            account_id="account-1",
            status="disabled",
        )
        active_memories = self.store.list_memories(
            subject="user-123",
            account_id="account-1",
            status="active",
        )
        soft_deleted = self.store.update_memory(
            memory.id,
            subject="user-123",
            account_id="account-1",
            status="deleted",
        )
        deleted = self.store.delete_memory_forever(
            memory.id,
            subject="user-123",
            account_id="account-1",
        )

        self.assertEqual(edited.content, "Prefers concise implementation plans.")
        self.assertEqual(disabled.status, "disabled")
        self.assertEqual(active_memories, ())
        self.assertEqual(soft_deleted.status, "deleted")
        self.assertTrue(deleted)
        self.assertIsNone(
            self.store.update_memory(
                memory.id,
                subject="user-456",
                account_id="account-1",
                content="No access",
            )
        )

    def test_context_includes_memory_summary_and_recent_messages(self) -> None:
        session = self.store.create_session(
            subject="user-123",
            account_id="account-1",
            title="Context",
        )
        memory = self.store.create_memory(
            subject="user-123",
            account_id="account-1",
            content="Uses SQLite.",
        )
        first = self.store.add_message(
            session.id,
            subject="user-123",
            account_id="account-1",
            role="user",
            content="Old question",
        )
        self.store.add_message(
            session.id,
            subject="user-123",
            account_id="account-1",
            role="assistant",
            content="Old answer",
        )
        recent = self.store.add_message(
            session.id,
            subject="user-123",
            account_id="account-1",
            role="user",
            content="Recent question",
        )
        self.store.upsert_summary(
            session.id,
            subject="user-123",
            account_id="account-1",
            summary="Earlier discussion covered setup.",
            source_message_id=first.id,
        )

        context = self.store.build_context(
            session.id,
            subject="user-123",
            account_id="account-1",
            recent_limit=1,
        )

        self.assertEqual([item.id for item in context.memories], [memory.id])
        self.assertEqual(context.summary.summary, "Earlier discussion covered setup.")
        self.assertEqual([message.id for message in context.recent_messages], [recent.id])
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_chat_persistence -v
```

Expected: FAIL with missing `add_message`, `create_memory`, or `build_context`.

- [ ] **Step 3: Implement message, memory, summary, and context methods**

Add these methods inside `ChatPersistenceStore`:

```python
    def add_message(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChatMessage:
        session = self.get_session(session_id, subject=subject, account_id=account_id)
        if session is None:
            raise KeyError("session not found")
        if role not in MESSAGE_ROLES:
            raise ValueError("invalid message role")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("message content is required")
        now = self._clock()
        message_id = _new_id("msg")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO chat_messages (
                    id, session_id, role, content, created_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    session_id,
                    role,
                    content,
                    now,
                    json.dumps(metadata or {}, sort_keys=True),
                ),
            )
            connection.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
        return self._get_message(message_id)

    def list_messages(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
        limit: int | None = None,
    ) -> tuple[ChatMessage, ...]:
        if self.get_session(session_id, subject=subject, account_id=account_id) is None:
            return ()
        sql = "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at ASC, id ASC"
        params: list[Any] = [session_id]
        if limit is not None:
            sql = (
                "SELECT * FROM ("
                "SELECT * FROM chat_messages WHERE session_id = ? "
                "ORDER BY created_at DESC, id DESC LIMIT ?"
                ") ORDER BY created_at ASC, id ASC"
            )
            params.append(max(0, limit))
        with self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()
        return tuple(_message_from_row(row) for row in rows)

    def create_memory(
        self,
        *,
        subject: str,
        account_id: str | None,
        content: str,
    ) -> PinnedMemory:
        self._validate_owner(subject)
        if not isinstance(content, str) or not content.strip():
            raise ValueError("memory content is required")
        now = self._clock()
        memory_id = _new_id("mem")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO pinned_memories (
                    id, subject, account_id, content, status,
                    created_at, updated_at, deleted_at
                ) VALUES (?, ?, ?, ?, 'active', ?, ?, NULL)
                """,
                (memory_id, subject, account_id, content.strip(), now, now),
            )
        memory = self.get_memory(memory_id, subject=subject, account_id=account_id)
        assert memory is not None
        return memory

    def list_memories(
        self,
        *,
        subject: str,
        account_id: str | None,
        status: str | None = None,
    ) -> tuple[PinnedMemory, ...]:
        self._validate_owner(subject)
        sql = "SELECT * FROM pinned_memories WHERE subject = ? AND account_id IS ?"
        params: list[Any] = [subject, account_id]
        if status is not None:
            if status not in MEMORY_STATUSES:
                raise ValueError("invalid memory status")
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY updated_at DESC, created_at DESC"
        with self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()
        return tuple(_memory_from_row(row) for row in rows)

    def get_memory(
        self,
        memory_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> PinnedMemory | None:
        self._validate_owner(subject)
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM pinned_memories
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (memory_id, subject, account_id),
            ).fetchone()
        return None if row is None else _memory_from_row(row)

    def update_memory(
        self,
        memory_id: str,
        *,
        subject: str,
        account_id: str | None,
        content: str | None = None,
        status: str | None = None,
    ) -> PinnedMemory | None:
        current = self.get_memory(memory_id, subject=subject, account_id=account_id)
        if current is None:
            return None
        if status is not None and status not in MEMORY_STATUSES:
            raise ValueError("invalid memory status")
        now = self._clock()
        next_content = current.content if content is None else content.strip()
        if not next_content:
            raise ValueError("memory content is required")
        next_status = status or current.status
        deleted_at = now if next_status == "deleted" else None
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE pinned_memories
                SET content = ?, status = ?, updated_at = ?, deleted_at = ?
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (next_content, next_status, now, deleted_at, memory_id, subject, account_id),
            )
        return self.get_memory(memory_id, subject=subject, account_id=account_id)

    def delete_memory_forever(
        self,
        memory_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> bool:
        self._validate_owner(subject)
        with self._connect() as connection:
            result = connection.execute(
                """
                DELETE FROM pinned_memories
                WHERE id = ? AND subject = ? AND account_id IS ?
                """,
                (memory_id, subject, account_id),
            )
        return result.rowcount > 0

    def upsert_summary(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
        summary: str,
        source_message_id: str | None,
    ) -> SessionSummary:
        if self.get_session(session_id, subject=subject, account_id=account_id) is None:
            raise KeyError("session not found")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("summary is required")
        now = self._clock()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO session_summaries (
                    session_id, summary, source_message_id, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    summary = excluded.summary,
                    source_message_id = excluded.source_message_id,
                    updated_at = excluded.updated_at
                """,
                (session_id, summary.strip(), source_message_id, now),
            )
        summary_record = self.get_summary(
            session_id,
            subject=subject,
            account_id=account_id,
        )
        assert summary_record is not None
        return summary_record

    def get_summary(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
    ) -> SessionSummary | None:
        if self.get_session(session_id, subject=subject, account_id=account_id) is None:
            return None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM session_summaries WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        return None if row is None else _summary_from_row(row)

    def build_context(
        self,
        session_id: str,
        *,
        subject: str,
        account_id: str | None,
        recent_limit: int,
    ) -> ChatContext:
        session = self.get_session(session_id, subject=subject, account_id=account_id)
        if session is None:
            raise KeyError("session not found")
        memories = (
            self.list_memories(subject=subject, account_id=account_id, status="active")
            if session.memory_enabled
            else ()
        )
        return ChatContext(
            memories=memories,
            summary=self.get_summary(session_id, subject=subject, account_id=account_id),
            recent_messages=self.list_messages(
                session_id,
                subject=subject,
                account_id=account_id,
                limit=recent_limit,
            ),
        )

    def _get_message(self, message_id: str) -> ChatMessage:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM chat_messages WHERE id = ?",
                (message_id,),
            ).fetchone()
        if row is None:
            raise KeyError("message not found")
        return _message_from_row(row)
```

Add row conversion helpers:

```python
def _message_from_row(row: sqlite3.Row) -> ChatMessage:
    return ChatMessage(
        id=str(row["id"]),
        session_id=str(row["session_id"]),
        role=str(row["role"]),
        content=str(row["content"]),
        created_at=int(row["created_at"]),
        metadata=json.loads(str(row["metadata_json"] or "{}")),
    )


def _summary_from_row(row: sqlite3.Row) -> SessionSummary:
    return SessionSummary(
        session_id=str(row["session_id"]),
        summary=str(row["summary"]),
        source_message_id=row["source_message_id"],
        updated_at=int(row["updated_at"]),
    )


def _memory_from_row(row: sqlite3.Row) -> PinnedMemory:
    return PinnedMemory(
        id=str(row["id"]),
        subject=str(row["subject"]),
        account_id=row["account_id"],
        content=str(row["content"]),
        status=str(row["status"]),
        created_at=int(row["created_at"]),
        updated_at=int(row["updated_at"]),
        deleted_at=None if row["deleted_at"] is None else int(row["deleted_at"]),
    )
```

- [ ] **Step 4: Run repository tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_chat_persistence -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/directpass_harness/chat_persistence.py tests/test_chat_persistence.py
git commit -m "feat: add chat messages and pinned memory"
```

## Task 3: Backend Session And Memory APIs

**Files:**
- Modify: `agent_harness/app.py`
- Modify: `tests/test_state_api.py`

- [ ] **Step 1: Add failing API tests**

Append to `StateApiTest`:

```python
    def test_chat_session_apis_are_account_scoped(self) -> None:
        from directpass_harness import ChatPersistenceStore

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            store.initialize()
            app_module.chat_store = store
            self.addCleanup(setattr, app_module, "chat_store", original_store)

            created = app_module.api_create_chat_session(
                {"subject": "user-123", "account_id": "account-1", "title": "Planning"}
            )
            listed = app_module.api_list_chat_sessions(
                subject="user-123",
                account_id="account-1",
                status="active",
            )
            blocked = app_module.api_get_chat_session(
                created["id"],
                subject="user-123",
                account_id="account-2",
            )
            renamed = app_module.api_update_chat_session(
                created["id"],
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "title": "Renamed",
                    "memory_enabled": False,
                },
            )

        self.assertEqual(created["title"], "Planning")
        self.assertEqual([item["id"] for item in listed["sessions"]], [created["id"]])
        self.assertEqual(blocked["error"], "session not found")
        self.assertEqual(renamed["title"], "Renamed")
        self.assertFalse(renamed["memory_enabled"])

    def test_memory_apis_are_account_scoped(self) -> None:
        from directpass_harness import ChatPersistenceStore

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            store.initialize()
            app_module.chat_store = store
            self.addCleanup(setattr, app_module, "chat_store", original_store)

            created = app_module.api_create_memory(
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "content": "Prefers direct answers.",
                }
            )
            listed = app_module.api_list_memories(
                subject="user-123",
                account_id="account-1",
            )
            blocked = app_module.api_update_memory(
                created["id"],
                {
                    "subject": "user-123",
                    "account_id": "account-2",
                    "content": "No access",
                },
            )

        self.assertEqual(created["content"], "Prefers direct answers.")
        self.assertEqual([item["id"] for item in listed["memories"]], [created["id"]])
        self.assertEqual(blocked["error"], "memory not found")
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api.StateApiTest.test_chat_session_apis_are_account_scoped tests.test_state_api.StateApiTest.test_memory_apis_are_account_scoped -v
```

Expected: FAIL with missing `chat_store` or missing API functions.

- [ ] **Step 3: Add store constant, serializers, and route functions**

Modify imports in `agent_harness/app.py`:

```python
    ChatMessage,
    ChatPersistenceStore,
    ChatSession,
    PinnedMemory,
    SessionSummary,
```

Add constants and store instance near the existing stores:

```python
CHAT_STORE = ROOT / ".agents" / "state" / "directpass_chat.sqlite3"
chat_store = ChatPersistenceStore(CHAT_STORE)
chat_store.initialize()
```

Add helpers below `chat_account_id`:

```python
def chat_identity(payload: dict[str, Any] | None = None) -> tuple[str, str | None]:
    payload = payload or {}
    return chat_subject(payload), chat_account_id(payload)


def session_to_public_dict(session: ChatSession) -> dict[str, Any]:
    return {
        "id": session.id,
        "subject": session.subject,
        "account_id": session.account_id,
        "title": session.title,
        "status": session.status,
        "memory_enabled": session.memory_enabled,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "archived_at": session.archived_at,
        "deleted_at": session.deleted_at,
    }


def message_to_public_dict(message: ChatMessage) -> dict[str, Any]:
    return {
        "id": message.id,
        "session_id": message.session_id,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
        "metadata": message.metadata,
    }


def memory_to_public_dict(memory: PinnedMemory) -> dict[str, Any]:
    return {
        "id": memory.id,
        "subject": memory.subject,
        "account_id": memory.account_id,
        "content": memory.content,
        "status": memory.status,
        "created_at": memory.created_at,
        "updated_at": memory.updated_at,
        "deleted_at": memory.deleted_at,
    }


def summary_to_public_dict(summary: SessionSummary | None) -> dict[str, Any] | None:
    if summary is None:
        return None
    return {
        "session_id": summary.session_id,
        "summary": summary.summary,
        "source_message_id": summary.source_message_id,
        "updated_at": summary.updated_at,
    }
```

Add routes before the existing `/api/chat/stream` route:

```python
@app.get("/api/chat/sessions")
def api_list_chat_sessions(
    subject: str | None = None,
    account_id: str | None = None,
    status: str = "active",
) -> dict[str, Any]:
    identity_payload = {"subject": subject, "account_id": account_id}
    owner_subject, owner_account_id = chat_identity(identity_payload)
    return {
        "sessions": [
            session_to_public_dict(session)
            for session in chat_store.list_sessions(
                subject=owner_subject,
                account_id=owner_account_id,
                status=status,
            )
        ]
    }


@app.post("/api/chat/sessions")
def api_create_chat_session(payload: dict[str, Any]) -> dict[str, Any]:
    subject, account_id = chat_identity(payload)
    session = chat_store.create_session(
        subject=subject,
        account_id=account_id,
        title=payload.get("title") if isinstance(payload.get("title"), str) else None,
        memory_enabled=bool(payload.get("memory_enabled", True)),
    )
    return session_to_public_dict(session)


@app.get("/api/chat/sessions/{session_id}")
def api_get_chat_session(
    session_id: str,
    subject: str | None = None,
    account_id: str | None = None,
) -> dict[str, Any]:
    owner_subject, owner_account_id = chat_identity(
        {"subject": subject, "account_id": account_id}
    )
    session = chat_store.get_session(
        session_id,
        subject=owner_subject,
        account_id=owner_account_id,
    )
    if session is None:
        return {"error": "session not found", "session_id": session_id}
    return {
        "session": session_to_public_dict(session),
        "messages": [
            message_to_public_dict(message)
            for message in chat_store.list_messages(
                session_id,
                subject=owner_subject,
                account_id=owner_account_id,
            )
        ],
        "summary": summary_to_public_dict(
            chat_store.get_summary(
                session_id,
                subject=owner_subject,
                account_id=owner_account_id,
            )
        ),
    }


@app.patch("/api/chat/sessions/{session_id}")
def api_update_chat_session(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    subject, account_id = chat_identity(payload)
    session = chat_store.update_session(
        session_id,
        subject=subject,
        account_id=account_id,
        title=payload.get("title") if "title" in payload else None,
        status=payload.get("status") if "status" in payload else None,
        memory_enabled=payload.get("memory_enabled") if "memory_enabled" in payload else None,
    )
    if session is None:
        return {"error": "session not found", "session_id": session_id}
    return session_to_public_dict(session)


@app.delete("/api/chat/sessions/{session_id}")
def api_delete_chat_session_forever(
    session_id: str,
    subject: str | None = None,
    account_id: str | None = None,
) -> dict[str, Any]:
    owner_subject, owner_account_id = chat_identity(
        {"subject": subject, "account_id": account_id}
    )
    deleted = chat_store.delete_session_forever(
        session_id,
        subject=owner_subject,
        account_id=owner_account_id,
    )
    if not deleted:
        return {"error": "session not found", "session_id": session_id}
    return {"deleted": True, "session_id": session_id}
```

Add memory routes:

```python
@app.get("/api/memory")
def api_list_memories(
    subject: str | None = None,
    account_id: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    owner_subject, owner_account_id = chat_identity(
        {"subject": subject, "account_id": account_id}
    )
    return {
        "memories": [
            memory_to_public_dict(memory)
            for memory in chat_store.list_memories(
                subject=owner_subject,
                account_id=owner_account_id,
                status=status,
            )
        ]
    }


@app.post("/api/memory")
def api_create_memory(payload: dict[str, Any]) -> dict[str, Any]:
    subject, account_id = chat_identity(payload)
    memory = chat_store.create_memory(
        subject=subject,
        account_id=account_id,
        content=str(payload.get("content") or ""),
    )
    return memory_to_public_dict(memory)


@app.patch("/api/memory/{memory_id}")
def api_update_memory(memory_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    subject, account_id = chat_identity(payload)
    memory = chat_store.update_memory(
        memory_id,
        subject=subject,
        account_id=account_id,
        content=payload.get("content") if "content" in payload else None,
        status=payload.get("status") if "status" in payload else None,
    )
    if memory is None:
        return {"error": "memory not found", "memory_id": memory_id}
    return memory_to_public_dict(memory)


@app.delete("/api/memory/{memory_id}")
def api_delete_memory_forever(
    memory_id: str,
    subject: str | None = None,
    account_id: str | None = None,
) -> dict[str, Any]:
    owner_subject, owner_account_id = chat_identity(
        {"subject": subject, "account_id": account_id}
    )
    deleted = chat_store.delete_memory_forever(
        memory_id,
        subject=owner_subject,
        account_id=owner_account_id,
    )
    if not deleted:
        return {"error": "memory not found", "memory_id": memory_id}
    return {"deleted": True, "memory_id": memory_id}
```

- [ ] **Step 4: Ensure FastAPI fallback supports patch and delete**

In the fallback `FastAPI` class inside `agent_harness/app.py`, add:

```python
        def patch(self, _path: str):
            def decorator(func):
                return func

            return decorator

        def delete(self, _path: str):
            def decorator(func):
                return func

            return decorator
```

- [ ] **Step 5: Run API tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api.StateApiTest.test_chat_session_apis_are_account_scoped tests.test_state_api.StateApiTest.test_memory_apis_are_account_scoped -v
```

Expected: PASS.

- [ ] **Step 6: Run related backend tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api -v
```

Expected: PASS.

- [ ] **Step 7: Commit**

```powershell
git add agent_harness/app.py tests/test_state_api.py
git commit -m "feat: expose chat session and memory APIs"
```

## Task 4: Persistent Session Streaming

**Files:**
- Modify: `agent_harness/app.py`
- Modify: `tests/test_state_api.py`

- [ ] **Step 1: Add failing tests for session-scoped streaming**

Append to `StateApiTest`:

```python
    def test_session_stream_persists_user_and_assistant_messages_with_memory_context(self) -> None:
        from directpass_harness import ChatPersistenceStore

        class FakeChatClient:
            def __init__(self) -> None:
                self.calls = []

            def stream_user_request(self, **kwargs):
                self.calls.append(kwargs)
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"hello"}',
                        event_id="evt-1",
                    )
                ]

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            original_client = app_module.chat_network_client
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            store.initialize()
            client = FakeChatClient()
            app_module.chat_store = store
            app_module.chat_network_client = client
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            self.addCleanup(setattr, app_module, "chat_network_client", original_client)
            session = store.create_session(
                subject="user-123",
                account_id="account-1",
                title="Persistent",
            )
            store.create_memory(
                subject="user-123",
                account_id="account-1",
                content="Prefers SQLite.",
            )

            response = app_module.api_chat_session_stream(
                session.id,
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "message": "Say hello",
                },
            )
            lines = list(response.body_iterator)
            messages = store.list_messages(
                session.id,
                subject="user-123",
                account_id="account-1",
            )

        self.assertIn('data: {"delta":"hello"}\n', lines)
        self.assertEqual([message.role for message in messages], ["user", "assistant"])
        self.assertEqual(messages[0].content, "Say hello")
        self.assertEqual(messages[1].content, "hello")
        payload = client.calls[0]["payload"]
        input_text = "\n".join(
            part["text"]
            for item in payload["input"]
            for part in item["content"]
            if "text" in part
        )
        self.assertIn("Pinned memories", input_text)
        self.assertIn("Prefers SQLite.", input_text)

    def test_session_stream_cross_account_access_returns_error_event(self) -> None:
        from directpass_harness import ChatPersistenceStore

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            store.initialize()
            app_module.chat_store = store
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            session = store.create_session(
                subject="user-123",
                account_id="account-1",
                title="Private",
            )

            response = app_module.api_chat_session_stream(
                session.id,
                {
                    "subject": "user-123",
                    "account_id": "account-2",
                    "message": "No access",
                },
            )
            lines = list(response.body_iterator)

        self.assertIn("event: error\n", lines)
        self.assertTrue(any("session not found" in line for line in lines))
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api.StateApiTest.test_session_stream_persists_user_and_assistant_messages_with_memory_context tests.test_state_api.StateApiTest.test_session_stream_cross_account_access_returns_error_event -v
```

Expected: FAIL with missing `api_chat_session_stream`.

- [ ] **Step 3: Add context payload helpers**

In `agent_harness/app.py`, add:

```python
def persistent_chat_payload(
    *,
    text: str,
    context,
    previous_response_id: str | None = None,
    previous_response_id_supported: bool = True,
) -> dict[str, Any]:
    messages = []
    if context.memories:
        memory_text = "\n".join(f"- {memory.content}" for memory in context.memories)
        messages.append(
            ContextMessage(
                role="system",
                content=f"Pinned memories for this account:\n{memory_text}",
                metadata={"pinned": True},
            )
        )
    if context.summary is not None:
        messages.append(
            ContextMessage(
                role="system",
                content=f"Session summary:\n{context.summary.summary}",
                metadata={"pinned": True},
            )
        )
    messages.extend(
        ContextMessage(role=message.role, content=message.content)
        for message in context.recent_messages
    )
    if not messages or messages[-1].content != text:
        messages.append(ContextMessage(role="user", content=text))

    request_payload: dict[str, Any] = {
        "model": "gpt-5.5",
        "instructions": CHAT_INSTRUCTIONS,
        "input": [conversation_input_item(message.role, message.content) for message in messages],
        "tools": LOCAL_TOOL_DEFINITIONS,
        "tool_choice": "auto",
        "parallel_tool_calls": True,
        "stream": True,
        "store": False,
    }
    if (
        previous_response_id
        and previous_response_id_supported
        and not context.summary
        and not context.memories
    ):
        request_payload["previous_response_id"] = previous_response_id
    return request_payload
```

- [ ] **Step 4: Implement session stream line generator and route**

Add before `api_chat_stream`:

```python
def chat_session_stream_lines(session_id: str, payload: dict[str, Any]) -> Any:
    subject, account_id = chat_identity(payload)
    text = latest_user_text(payload)
    session = chat_store.get_session(session_id, subject=subject, account_id=account_id)
    if session is None:
        yield from sse_response_lines(
            SseEvent(
                event="error",
                data=json.dumps({"error": "session not found"}, separators=(",", ":")),
            )
        )
        return

    chat_store.add_message(
        session_id,
        subject=subject,
        account_id=account_id,
        role="user",
        content=text,
    )
    context = chat_store.build_context(
        session_id,
        subject=subject,
        account_id=account_id,
        recent_limit=chat_history_window(),
    )
    supports_previous_response = previous_response_id_supported(subject, account_id)
    request_payload = persistent_chat_payload(
        text=text,
        context=context,
        previous_response_id=payload.get("previous_response_id")
        if isinstance(payload.get("previous_response_id"), str)
        else None,
        previous_response_id_supported=supports_previous_response,
    )
    assistant_parts: list[str] = []
    try:
        for event in chat_network_client.stream_user_request(
            subject=subject,
            account_id=account_id,
            payload=request_payload,
        ):
            event_payload = json.loads(event.data)
            delta = event_payload.get("delta")
            if isinstance(delta, str):
                assistant_parts.append(delta)
            yield from sse_response_lines(event)
        assistant_text = "".join(assistant_parts)
        if assistant_text:
            chat_store.add_message(
                session_id,
                subject=subject,
                account_id=account_id,
                role="assistant",
                content=assistant_text,
            )
    except (CodexAPIError, DirectPassNetworkError, ValueError) as exc:
        chat_store.add_message(
            session_id,
            subject=subject,
            account_id=account_id,
            role="assistant",
            content=f"Stream failed: {exc}",
            metadata={"error": True},
        )
        yield from sse_response_lines(
            SseEvent(
                event="error",
                data=json.dumps({"error": str(exc)}, separators=(",", ":")),
            )
        )


@app.post("/api/chat/sessions/{session_id}/stream")
def api_chat_session_stream(session_id: str, payload: dict[str, Any]) -> StreamingResponse:
    return StreamingResponse(
        chat_session_stream_lines(session_id, payload),
        media_type="text/event-stream",
    )
```

- [ ] **Step 5: Run targeted streaming tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api.StateApiTest.test_session_stream_persists_user_and_assistant_messages_with_memory_context tests.test_state_api.StateApiTest.test_session_stream_cross_account_access_returns_error_event -v
```

Expected: PASS.

- [ ] **Step 6: Run existing stream tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api.StateApiTest.test_api_chat_stream_compacts_messages_and_proxies_sse_events tests.test_state_api.StateApiTest.test_chat_stream_retries_with_manual_history_after_previous_response_id_rejection -v
```

Expected: PASS. These compatibility tests prove the old stream route still works.

- [ ] **Step 7: Commit**

```powershell
git add agent_harness/app.py tests/test_state_api.py
git commit -m "feat: persist session chat streams"
```

## Task 5: SQLite Ignore Rules

**Files:**
- Modify: `.gitignore`
- Test: manual `git status --short`

- [ ] **Step 1: Add failing ignore assertion**

Run:

```powershell
git check-ignore .agents/state/directpass_chat.sqlite3
```

Expected: non-zero exit code because the file is not ignored yet.

- [ ] **Step 2: Update `.gitignore`**

Append:

```gitignore
.agents/state/*.sqlite3
.agents/state/*.sqlite3-*
```

- [ ] **Step 3: Verify ignore rule**

Run:

```powershell
git check-ignore .agents/state/directpass_chat.sqlite3
```

Expected output:

```text
.agents/state/directpass_chat.sqlite3
```

- [ ] **Step 4: Commit**

```powershell
git add .gitignore
git commit -m "chore: ignore local chat sqlite database"
```

## Task 6: Frontend Session Workspace

**Files:**
- Modify: `frontend/src/App.jsx`
- Modify: `tests/test_frontend_dashboard.py`
- Modify: `tests/test_streaming.py`

- [ ] **Step 1: Add failing frontend source assertions**

Update `tests/test_frontend_dashboard.py`:

```python
    def test_chat_workspace_defines_sessions_and_memory_controls(self) -> None:
        app_source = (FRONTEND / "src" / "App.jsx").read_text(encoding="utf-8")

        self.assertIn('id: "memory", label: "Memory"', app_source)
        self.assertIn("chatSessions", app_source)
        self.assertIn("selectedSessionId", app_source)
        self.assertIn("loadChatSessions", app_source)
        self.assertIn("createChatSession", app_source)
        self.assertIn("updateChatSession", app_source)
        self.assertIn("deleteChatSessionForever", app_source)
        self.assertIn("MemoryPage", app_source)
        self.assertIn("memoryEnabled", app_source)
        self.assertIn("Save to memory", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/chat/sessions`", app_source)
        self.assertIn("fetch(`${apiOrigin}/api/memory`", app_source)
```

Update `tests/test_streaming.py`:

```python
    def test_frontend_posts_messages_to_selected_session_stream(self) -> None:
        source = APP_JSX.read_text(encoding="utf-8")

        self.assertIn("selectedSessionId", source)
        self.assertIn("fetch(`${apiOrigin}/api/chat/sessions/${selectedSessionId}/stream`", source)
        self.assertIn("loadSessionDetail", source)
        self.assertIn("setSelectedSessionId(session.id)", source)
```

- [ ] **Step 2: Run frontend source tests and verify they fail**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_frontend_dashboard.FrontendDashboardTest.test_chat_workspace_defines_sessions_and_memory_controls tests.test_streaming.StreamingUiTest.test_frontend_posts_messages_to_selected_session_stream -v
```

Expected: FAIL with missing strings.

- [ ] **Step 3: Add Memory navigation and chat state**

In `frontend/src/App.jsx`, update `navigationItems`:

```javascript
  { id: "memory", label: "Memory", eyebrow: "Pinned context", glyph: "M" },
```

Add state inside `App`:

```javascript
  const [chatSessions, setChatSessions] = useState([]);
  const [selectedSessionId, setSelectedSessionId] = useState(null);
  const [sessionStatus, setSessionStatus] = useState("idle");
  const [memories, setMemories] = useState([]);
  const [memoryDraft, setMemoryDraft] = useState("");
  const [memoryStatus, setMemoryStatus] = useState("idle");
```

Update logout reset:

```javascript
    setChatSessions([]);
    setSelectedSessionId(null);
    setSessionStatus("idle");
    setMemories([]);
    setMemoryDraft("");
    setMemoryStatus("idle");
```

- [ ] **Step 4: Add session and memory API functions inside `App`**

Add these functions before `handleSubmit`:

```javascript
  async function loadChatSessions() {
    setSessionStatus("loading");
    const response = await fetch(`${apiOrigin}/api/chat/sessions`);
    if (!response.ok) {
      setSessionStatus("interrupted");
      return;
    }
    const payload = await response.json();
    const nextSessions = Array.isArray(payload.sessions) ? payload.sessions : [];
    setChatSessions(nextSessions);
    if (!selectedSessionId && nextSessions[0]) {
      setSelectedSessionId(nextSessions[0].id);
      await loadSessionDetail(nextSessions[0].id);
    }
    setSessionStatus("loaded");
  }

  async function loadSessionDetail(sessionId) {
    const response = await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}`);
    const payload = await response.json();
    if (payload.error) {
      setSessionStatus("interrupted");
      return;
    }
    setSelectedSessionId(sessionId);
    setMessages(
      (payload.messages || []).map((message) => ({
        id: message.id,
        role: message.role,
        content: message.content,
      })),
    );
  }

  async function createChatSession() {
    const response = await fetch(`${apiOrigin}/api/chat/sessions`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ title: "New chat" }),
    });
    const session = await response.json();
    setChatSessions((current) => [session, ...current]);
    setSelectedSessionId(session.id);
    setMessages([]);
    return session;
  }

  async function updateChatSession(sessionId, patch) {
    const response = await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(patch),
    });
    const session = await response.json();
    if (!session.error) {
      setChatSessions((current) =>
        current.map((item) => (item.id === session.id ? session : item)),
      );
    }
    return session;
  }

  async function deleteChatSessionForever(sessionId) {
    await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}`, {
      method: "DELETE",
    });
    setChatSessions((current) => current.filter((item) => item.id !== sessionId));
    if (selectedSessionId === sessionId) {
      setSelectedSessionId(null);
      setMessages(initialMessages);
    }
  }

  async function loadMemories() {
    setMemoryStatus("loading");
    const response = await fetch(`${apiOrigin}/api/memory`);
    const payload = await response.json();
    setMemories(Array.isArray(payload.memories) ? payload.memories : []);
    setMemoryStatus("loaded");
  }

  async function createMemory(content = memoryDraft) {
    const cleanContent = content.trim();
    if (!cleanContent) {
      return;
    }
    const response = await fetch(`${apiOrigin}/api/memory`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ content: cleanContent }),
    });
    const memory = await response.json();
    setMemories((current) => [memory, ...current]);
    setMemoryDraft("");
  }
```

Add effects:

```javascript
  useEffect(() => {
    if (view !== "app") {
      return undefined;
    }
    loadChatSessions();
    loadMemories();
    return undefined;
  }, [view]);
```

- [ ] **Step 5: Update chat submission to use session stream**

At the start of `handleSubmit`, after `prompt` validation:

```javascript
    let sessionId = selectedSessionId;
    if (!sessionId) {
      const session = await createChatSession();
      sessionId = session.id;
    }
```

Change the fetch URL:

```javascript
      const response = await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}/stream`, {
```

After completion, refresh session detail:

```javascript
      await loadSessionDetail(sessionId);
      await loadChatSessions();
```

- [ ] **Step 6: Pass session data into `ChatPage` and render Memory page**

Update the `ChatPage` call:

```javascript
          <ChatPage
            chatSessions={chatSessions}
            draft={draft}
            isSending={isSending}
            latestAssistantText={latestAssistantText}
            messages={messages}
            onCreateSession={createChatSession}
            onDeleteSessionForever={deleteChatSessionForever}
            onDraftChange={setDraft}
            onSaveMemory={createMemory}
            onSelectSession={loadSessionDetail}
            onSubmit={handleSubmit}
            onUpdateSession={updateChatSession}
            selectedSessionId={selectedSessionId}
            sendStatus={sendStatus}
            sendStatusDetails={sendStatusDetails}
            sessionStatus={sessionStatus}
          />
```

Add:

```javascript
        {activePage === "memory" ? (
          <MemoryPage
            memories={memories}
            memoryDraft={memoryDraft}
            memoryStatus={memoryStatus}
            onCreateMemory={createMemory}
            onMemoryDraftChange={setMemoryDraft}
          />
        ) : null}
```

- [ ] **Step 7: Update `ChatPage` component signature and UI**

Update parameters:

```javascript
function ChatPage({
  chatSessions,
  draft,
  isSending,
  latestAssistantText,
  messages,
  onCreateSession,
  onDeleteSessionForever,
  onDraftChange,
  onSaveMemory,
  onSelectSession,
  onSubmit,
  onUpdateSession,
  selectedSessionId,
  sendStatus,
  sendStatusDetails,
  sessionStatus,
}) {
```

Inside the top of the returned section, add a session panel:

```javascript
      <aside className={`${panelClass} grid content-start gap-3 p-4`} aria-label="Chat sessions">
        <PanelHeading title="Sessions" meta={sessionStatus} />
        <button className={secondaryButton} type="button" onClick={onCreateSession}>
          New chat
        </button>
        <div className="grid gap-2">
          {chatSessions.map((session) => (
            <button
              className={`rounded-lg border p-3 text-left ${
                selectedSessionId === session.id
                  ? "border-emerald-700 bg-emerald-50"
                  : "border-slate-200 bg-white"
              }`}
              type="button"
              onClick={() => onSelectSession(session.id)}
              key={session.id}
            >
              <strong className="block text-sm text-slate-950">{session.title}</strong>
              <span className="text-xs font-extrabold uppercase text-slate-500">
                memory {session.memory_enabled ? "on" : "off"}
              </span>
            </button>
          ))}
        </div>
        {selectedSessionId ? (
          <div className="grid grid-cols-2 gap-2">
            <button
              className={secondaryButton}
              type="button"
              onClick={() => onUpdateSession(selectedSessionId, { status: "archived" })}
            >
              Archive
            </button>
            <button
              className={secondaryButton}
              type="button"
              onClick={() => onDeleteSessionForever(selectedSessionId)}
            >
              Delete forever
            </button>
          </div>
        ) : null}
      </aside>
```

Add a memory toggle button near the conversation heading:

```javascript
        <button
          className={secondaryButton}
          type="button"
          disabled={!selectedSessionId}
          onClick={() => {
            const session = chatSessions.find((item) => item.id === selectedSessionId);
            if (session) {
              onUpdateSession(selectedSessionId, {
                memory_enabled: !session.memory_enabled,
              });
            }
          }}
        >
          memoryEnabled
        </button>
```

Add a message action inside each message article:

```javascript
              <button
                className="justify-self-start text-xs font-extrabold uppercase text-emerald-800"
                type="button"
                onClick={() => onSaveMemory(message.content)}
              >
                Save to memory
              </button>
```

- [ ] **Step 8: Add `MemoryPage` component**

Add before `SkillsPage`:

```javascript
function MemoryPage({
  memories,
  memoryDraft,
  memoryStatus,
  onCreateMemory,
  onMemoryDraftChange,
}) {
  return (
    <section className="grid content-start gap-4" aria-label="Memory page">
      <section className={`${panelClass} grid gap-3 p-4`}>
        <PanelHeading title="Pinned memories" meta={memoryStatus} />
        <form
          className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_120px]"
          onSubmit={(event) => {
            event.preventDefault();
            onCreateMemory();
          }}
        >
          <textarea
            className="min-h-20 rounded-lg border border-slate-300 px-3 py-3 outline-none transition focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100"
            value={memoryDraft}
            onChange={(event) => onMemoryDraftChange(event.target.value)}
            placeholder="Add a pinned memory..."
          />
          <button className={primaryButton} type="submit">
            Add memory
          </button>
        </form>
        <div className="grid gap-2">
          {memories.map((memory) => (
            <article className="rounded-lg border border-slate-200 bg-white p-3" key={memory.id}>
              <span className="text-xs font-extrabold uppercase text-slate-500">
                {memory.status}
              </span>
              <p className="mt-1 leading-6 text-slate-700">{memory.content}</p>
            </article>
          ))}
        </div>
      </section>
    </section>
  );
}
```

- [ ] **Step 9: Run frontend source tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_frontend_dashboard tests.test_streaming -v
```

Expected: PASS.

- [ ] **Step 10: Run frontend build**

Run:

```powershell
cd frontend
npm run build
```

Expected: Vite production build succeeds.

- [ ] **Step 11: Commit**

```powershell
git add frontend/src/App.jsx tests/test_frontend_dashboard.py tests/test_streaming.py
git commit -m "feat: add chat sessions and memory UI"
```

## Task 7: Summary Pipeline

**Files:**
- Modify: `agent_harness/app.py`
- Modify: `tests/test_state_api.py`

- [ ] **Step 1: Add failing summary update test**

Append to `StateApiTest`:

```python
    def test_session_stream_updates_summary_after_threshold(self) -> None:
        from directpass_harness import ChatPersistenceStore

        class FakeChatClient:
            def stream_user_request(self, **kwargs):
                return [
                    SseEvent(
                        event="response.output_text.delta",
                        data='{"delta":"summary reply"}',
                    )
                ]

        with TemporaryDirectory() as tempdir:
            original_store = app_module.chat_store
            original_client = app_module.chat_network_client
            store = ChatPersistenceStore(Path(tempdir) / "chat.sqlite3")
            store.initialize()
            app_module.chat_store = store
            app_module.chat_network_client = FakeChatClient()
            self.addCleanup(setattr, app_module, "chat_store", original_store)
            self.addCleanup(setattr, app_module, "chat_network_client", original_client)
            session = store.create_session(
                subject="user-123",
                account_id="account-1",
                title="Summary",
            )
            for index in range(8):
                store.add_message(
                    session.id,
                    subject="user-123",
                    account_id="account-1",
                    role="user" if index % 2 == 0 else "assistant",
                    content=f"Older message {index}",
                )

            response = app_module.api_chat_session_stream(
                session.id,
                {
                    "subject": "user-123",
                    "account_id": "account-1",
                    "message": "Trigger summary",
                },
            )
            list(response.body_iterator)
            summary = store.get_summary(
                session.id,
                subject="user-123",
                account_id="account-1",
            )

        self.assertIsNotNone(summary)
        self.assertIn("Earlier session messages", summary.summary)
```

- [ ] **Step 2: Run test and verify it fails**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api.StateApiTest.test_session_stream_updates_summary_after_threshold -v
```

Expected: FAIL because no summary update happens.

- [ ] **Step 3: Add deterministic summary helper**

Add to `agent_harness/app.py`:

```python
def maybe_update_session_summary(
    session_id: str,
    *,
    subject: str,
    account_id: str | None,
) -> None:
    messages = chat_store.list_messages(
        session_id,
        subject=subject,
        account_id=account_id,
    )
    window = chat_history_window()
    if len(messages) <= window + 2:
        return
    older = messages[: -window]
    if not older:
        return
    lines = ["Earlier session messages:"]
    for message in older[-8:]:
        excerpt = " ".join(message.content.split())[:120]
        lines.append(f"- {message.role}: {excerpt}")
    chat_store.upsert_summary(
        session_id,
        subject=subject,
        account_id=account_id,
        summary="\n".join(lines),
        source_message_id=older[-1].id,
    )
```

Call it after assistant message persistence in `chat_session_stream_lines`:

```python
            maybe_update_session_summary(
                session_id,
                subject=subject,
                account_id=account_id,
            )
```

- [ ] **Step 4: Run summary test**

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_state_api.StateApiTest.test_session_stream_updates_summary_after_threshold -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add agent_harness/app.py tests/test_state_api.py
git commit -m "feat: summarize older session context"
```

## Task 8: Full Verification

**Files:**
- No planned source edits unless verification exposes a defect.

- [ ] **Step 1: Run backend test suite**

Run:

```powershell
.\make.bat test
```

Expected: all backend and source-level tests pass.

- [ ] **Step 2: Run frontend production build**

Run:

```powershell
cd frontend
npm run build
```

Expected: Vite build succeeds.

- [ ] **Step 3: Run broad gate**

Run from repo root:

```powershell
.\make.bat check
```

Expected: backend tests and frontend production build pass.

- [ ] **Step 4: Inspect git status**

Run:

```powershell
git status --short
```

Expected: only intentional files from this feature are modified or staged; unrelated pre-existing workspace changes are not reverted.

- [ ] **Step 5: Handle verification fixes without a vague catch-all commit**

If Task 8 exposes a defect, return to the task that introduced the defect, add a failing test there, make the smallest fix, rerun that task's targeted command, and amend that task's commit only if the task commit has not been shared. If the task commit should not be amended, make a precise follow-up commit naming the exact failing behavior, for example:

```powershell
git add agent_harness/app.py tests/test_state_api.py
git commit -m "fix: preserve assistant text after session stream"
```

If Task 8 required no fixes, do not create an empty commit.
