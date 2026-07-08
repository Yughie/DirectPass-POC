"""Chat session and streaming routes."""


def register(runtime) -> None:
    @runtime.app.get("/api/chat/sessions")
    def api_list_chat_sessions(
        subject: str | None = None,
        account_id: str | None = None,
    ) -> dict[str, runtime.Any]:
        resolved_subject, resolved_account_id = runtime.resolve_chat_identity(
            {"subject": subject, "account_id": account_id}
        )
        return {
            "sessions": [
                runtime.session_to_public_dict(session)
                for session in runtime.active_chat_store().list_sessions(
                    subject=resolved_subject,
                    account_id=resolved_account_id,
                )
            ]
        }

    @runtime.app.post("/api/chat/sessions")
    def api_create_chat_session(payload: dict[str, runtime.Any]) -> dict[str, runtime.Any]:
        subject, account_id = runtime.resolve_chat_identity(payload)
        session = runtime.active_chat_store().create_session(
            subject=subject,
            account_id=account_id,
            title=str(payload.get("title") or "New chat"),
            memory_enabled=bool(payload.get("memory_enabled", True)),
        )
        return runtime.session_to_public_dict(session)

    @runtime.app.get("/api/chat/sessions/{session_id}")
    def api_get_chat_session(
        session_id: str,
        subject: str | None = None,
        account_id: str | None = None,
    ) -> dict[str, runtime.Any]:
        resolved_subject, resolved_account_id = runtime.resolve_chat_identity(
            {"subject": subject, "account_id": account_id}
        )
        store = runtime.active_chat_store()
        session = store.get_session(
            session_id,
            subject=resolved_subject,
            account_id=resolved_account_id,
        )
        if session is None:
            return {"error": "session not found", "session_id": session_id}
        return {
            **runtime.session_to_public_dict(session),
            "messages": [
                runtime.message_to_public_dict(message)
                for message in store.list_messages(session_id)
            ],
        }

    @runtime.app.patch("/api/chat/sessions/{session_id}")
    def api_update_chat_session(
        session_id: str,
        payload: dict[str, runtime.Any],
    ) -> dict[str, runtime.Any]:
        subject, account_id = runtime.resolve_chat_identity(payload)
        session = runtime.active_chat_store().update_session(
            session_id,
            subject=subject,
            account_id=account_id,
            title=str(payload["title"]) if "title" in payload else None,
            memory_enabled=payload.get("memory_enabled") if "memory_enabled" in payload else None,
            status=str(payload["status"]) if "status" in payload else None,
        )
        if session is None:
            return {"error": "session not found", "session_id": session_id}
        return runtime.session_to_public_dict(session)

    @runtime.app.delete("/api/chat/sessions/{session_id}")
    def api_delete_chat_session_forever(
        session_id: str,
        subject: str | None = None,
        account_id: str | None = None,
    ) -> dict[str, runtime.Any]:
        resolved_subject, resolved_account_id = runtime.resolve_chat_identity(
            {"subject": subject, "account_id": account_id}
        )
        deleted = runtime.active_chat_store().delete_session_forever(
            session_id,
            subject=resolved_subject,
            account_id=resolved_account_id,
        )
        if not deleted:
            return {"error": "session not found", "session_id": session_id}
        return {"deleted": True, "session_id": session_id}

    @runtime.app.post("/api/chat/sessions/{session_id}/stream")
    def api_chat_session_stream(
        session_id: str,
        payload: dict[str, runtime.Any],
    ) -> runtime.StreamingResponse:
        return runtime.StreamingResponse(
            runtime.chat_session_stream_lines(session_id, payload),
            media_type="text/event-stream",
        )

    @runtime.app.post("/api/chat/stream")
    def api_chat_stream(payload: dict[str, runtime.Any]) -> runtime.StreamingResponse:
        return runtime.StreamingResponse(
            runtime.chat_stream_lines(payload),
            media_type="text/event-stream",
        )

    runtime.api_list_chat_sessions = api_list_chat_sessions
    runtime.api_create_chat_session = api_create_chat_session
    runtime.api_get_chat_session = api_get_chat_session
    runtime.api_update_chat_session = api_update_chat_session
    runtime.api_delete_chat_session_forever = api_delete_chat_session_forever
    runtime.api_chat_session_stream = api_chat_session_stream
    runtime.api_chat_stream = api_chat_stream
