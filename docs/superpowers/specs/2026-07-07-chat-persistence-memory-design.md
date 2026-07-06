# Chat Persistence And Memory Design

## Context

DirectPass currently has a FastAPI backend, a React/Vite frontend, and a ChatGPT account connection flow. The chat UI holds a single in-memory transcript and posts recent messages to the backend stream endpoint. Once the app refreshes or the user wants a separate topic, the conversation is not managed as a durable account-owned chat.

This design adds SQLite-backed chat sessions and manual pinned memory. The feature should feel similar to a professional chat product: users can create fresh chats, resume prior topics, archive or trash old sessions, delete forever when intentional, and manage account-level memories that can be reused across chats.

The selected approach is a SQLite repository layer using Python's built-in `sqlite3`. The first version should avoid ORM complexity while still keeping the data model, account isolation, and migration path professional.

## Goals

- Persist chat sessions and messages in SQLite.
- Attach sessions and memories to the logged-in ChatGPT identity using `(subject, account_id)`.
- Support fresh chat, resume chat, rename, archive, trash, restore, and delete forever.
- Add manual pinned memory tied to the same account identity.
- Include pinned memory by default, with a per-session memory toggle.
- Build model context from pinned memory, a session summary, recent messages, and the current user message.
- Keep all memory writes explicit and user-approved in the first version.
- Preserve the existing streaming chat behavior while making it durable.

## Non-Goals

- Do not add a full local DirectPass user system in the first version.
- Do not add SQLAlchemy or another ORM until the feature proves it needs one.
- Do not silently create memories from chat content.
- Do not build semantic/vector memory search in the first version.
- Do not sync chat history across machines.
- Do not store auth tokens in the chat database.

## Architecture

Add a focused persistence module, `src/directpass_harness/chat_persistence.py`, responsible for:

- opening the SQLite database
- enabling foreign keys
- applying simple schema migrations
- creating, listing, updating, archiving, trashing, restoring, and permanently deleting chat sessions
- storing and retrieving chat messages
- storing and retrieving session summaries
- creating, editing, disabling, soft-deleting, and permanently deleting pinned memories
- building account-scoped query results

The API layer in `agent_harness/app.py` should remain thin. It should validate request payloads, resolve the account identity, call the repository, and stream model responses. The frontend should never be trusted as the source of ownership. The long-term ownership source is the backend-resolved ChatGPT login identity.

The streaming chat flow becomes:

1. User selects or creates a chat session.
2. User sends a message.
3. Backend verifies the session belongs to the current `(subject, account_id)`.
4. Backend saves the user message.
5. Backend builds model context from pinned memory, session summary, recent messages, and the current user message.
6. Backend streams the assistant response.
7. Backend saves the assistant message.
8. Backend updates the session activity timestamp.
9. Backend updates the rolling session summary when the summary threshold is reached.

## Database Schema

Use a local SQLite database at `.agents/state/directpass_chat.sqlite3`, excluded from git. The database should be treated as sensitive local data because it contains private chat text and user memories.

### `schema_migrations`

Tracks applied schema migrations.

Important fields:

- `id`
- `applied_at`

### `chat_sessions`

Stores one conversation topic.

Important fields:

- `id`
- `subject`
- `account_id`
- `title`
- `status`: `active`, `archived`, or `trashed`
- `memory_enabled`
- `created_at`
- `updated_at`
- `archived_at`
- `deleted_at`

`deleted_at` marks a session moved to trash. Delete forever physically removes the session and its messages.

### `chat_messages`

Stores individual messages in a session.

Important fields:

- `id`
- `session_id`
- `role`: `user` or `assistant` in the first version
- `content`
- `created_at`
- `metadata_json`

Messages should be ordered by creation time and constrained to a valid owning session.

### `session_summaries`

Stores compressed older context for a session.

Important fields:

- `session_id`
- `summary`
- `source_message_id`
- `updated_at`

`source_message_id` marks the latest message covered by the summary.

### `pinned_memories`

Stores account-level, user-approved memory entries.

Important fields:

- `id`
- `subject`
- `account_id`
- `content`
- `status`: `active`, `disabled`, or `deleted`
- `created_at`
- `updated_at`
- `deleted_at`

Only active, non-deleted memories are included in model context.

### Indexes

Add indexes for:

- sessions by `(subject, account_id, status, updated_at)`
- messages by `(session_id, created_at)`
- memories by `(subject, account_id, status, updated_at)`

## API Routes

Add REST-style routes under `/api/chat` and `/api/memory`.

### Chat Session Routes

- `GET /api/chat/sessions`
  Lists sessions for the current `(subject, account_id)`, filtered by status.

- `POST /api/chat/sessions`
  Creates a fresh chat session. Title is optional. New sessions default to `memory_enabled = true`.

- `GET /api/chat/sessions/{session_id}`
  Returns session details, recent messages, and summary metadata.

- `PATCH /api/chat/sessions/{session_id}`
  Renames a session, toggles memory, archives, restores, or moves a session to trash.

- `DELETE /api/chat/sessions/{session_id}`
  Permanently deletes a session and its messages. The implementation should require either a trashed session or an explicit delete-forever request.

- `POST /api/chat/sessions/{session_id}/stream`
  Sends a message inside an existing session, persists the user message, streams the assistant response, and persists the assistant response.

### Memory Routes

- `GET /api/memory`
  Lists pinned memories for the current `(subject, account_id)`.

- `POST /api/memory`
  Creates a manual pinned memory.

- `PATCH /api/memory/{memory_id}`
  Edits, disables, re-enables, or soft-deletes a memory.

- `DELETE /api/memory/{memory_id}`
  Permanently deletes a memory.

Every route must scope reads and writes by `(subject, account_id)`. If a session or memory exists but belongs to another account identity, the API should respond as if it does not exist.

The current app can keep compatibility with payload-supplied `subject` and `account_id` while the identity plumbing is improved, but the design target is backend-resolved identity.

## Frontend Behavior

The chat UI should become a session-based workspace.

Main chat experience:

- session list sorted by most recent activity
- selected chat transcript in the main panel
- session title and memory toggle visible near the chat header
- new chat action that creates a fresh session and clears the visible transcript
- composer sends into the selected session

Session actions:

- New chat creates a session with memory enabled by default.
- Rename updates the title.
- Archive removes a session from the active list but keeps it recoverable.
- Move to trash hides a session from active and archived views.
- Restore brings archived or trashed sessions back to active.
- Delete forever permanently removes the session after confirmation.

Memory UI:

- Add a lightweight Memory page or panel.
- Show pinned memories with active and disabled states.
- Allow add, edit, disable, soft-delete, and permanent delete.
- Add a Save to memory action from chat messages that opens a pre-filled memory entry and still requires confirmation.
- Show whether memory is enabled for the selected session.

Memory must be visible and controllable. The product should not feel like it is secretly remembering things.

## Memory And Context Flow

For each user message, build model context in this order:

1. Existing DirectPass system instruction.
2. Pinned memory block, only when the selected session has `memory_enabled = true`.
3. Session summary, if one exists for this session.
4. Recent messages, using the existing window and max-character behavior as the baseline.
5. Current user message.

Pinned memory belongs to the account identity. Session summaries belong to a single chat session.

Manual memory creation:

- User can add memory from the Memory page.
- User can choose Save to memory from a chat message.
- The user can edit the proposed memory text before saving.
- No automatic memory writes happen in the first version.

Future suggested memories can be modeled as a pending status or separate proposal table, but that is outside the first implementation.

Summary behavior:

- The design includes a rolling session summary.
- Basic persistence can land before automatic summary generation.
- Once enabled, summaries should update after a threshold, such as when messages outside the recent window exceed a count or character limit.
- Summary updates should never mix content from another session or account.

## Error Handling And Security

Every stored object must be account-scoped.

Security rules:

- Sessions and pinned memories belong to `(subject, account_id)`.
- The backend must never trust a session id alone.
- Cross-account access returns `404`.
- SQL must be parameterized.
- SQLite foreign keys must be enabled.
- The database is local sensitive data and must not be committed.
- Auth tokens stay in the existing token store and are not copied into the chat database.

Streaming failure behavior:

- If the user message is saved but the assistant stream fails, store a recoverable state such as an unanswered user message or assistant error marker.
- The UI should show a retry option.
- Retry should reuse saved session context and avoid duplicating the user message unless the user explicitly sends it again.
- If assistant persistence fails after a visible stream completes, the UI should report that the answer may not survive refresh.

Deletion behavior:

- Archive and trash are reversible.
- Delete forever physically removes the data.
- Pinned memories support disable or soft-delete first, then permanent delete.

## Testing

Add backend coverage for:

- schema initialization and idempotent migrations
- session creation and listing for the matching `(subject, account_id)`
- cross-account session access returning not found
- rename, archive, trash, restore, and delete forever
- message ordering and account-scoped retrieval
- pinned memory create, edit, disable, soft-delete, and permanent delete
- context building with memory enabled
- context building with memory disabled
- context building with session summary and recent messages
- streaming failure leaving a recoverable record

Add frontend coverage or build checks for:

- session list rendering
- new chat flow
- switching sessions
- memory toggle visibility
- Memory page or panel rendering
- Save to memory confirmation flow

Because this is cross-cutting backend and frontend work, the verification gate should be:

```powershell
.\make.bat check
```

## Rollout Plan

1. Add SQLite repository and backend tests.
2. Add backend session and memory APIs.
3. Update chat streaming to persist messages and build context from SQLite.
4. Add frontend session list and new chat flow.
5. Add memory page or panel and Save to memory action.
6. Add archive, trash, restore, and delete forever UI.
7. Add rolling summary updates after basic persistence works.
8. Run the broad verification gate.

## Acceptance Criteria

- Users can create separate chat sessions for different topics.
- Users can resume persisted chat sessions after refresh.
- Sessions and memories are scoped to `(subject, account_id)`.
- Users can archive, trash, restore, and permanently delete sessions.
- Users can manually create, edit, disable, and delete pinned memories.
- Memory is included by default but can be disabled per session.
- Model context uses pinned memory, session summary, recent messages, and current message in a predictable order.
- Failed streams leave recoverable persisted state.
- The SQLite database is excluded from git and treated as sensitive local data.
- Existing chat behavior remains recognizable while becoming durable.
