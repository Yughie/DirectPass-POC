"""Pinned memory routes."""


def register(runtime) -> None:
    @runtime.app.get("/api/memory")
    def api_list_memories(
        subject: str | None = None,
        account_id: str | None = None,
    ) -> dict[str, runtime.Any]:
        resolved_subject, resolved_account_id = runtime.resolve_chat_identity(
            {"subject": subject, "account_id": account_id}
        )
        return {
            "memories": [
                runtime.memory_to_public_dict(memory)
                for memory in runtime.active_chat_store().list_memories(
                    subject=resolved_subject,
                    account_id=resolved_account_id,
                )
            ]
        }

    @runtime.app.post("/api/memory")
    def api_create_memory(payload: dict[str, runtime.Any]) -> dict[str, runtime.Any]:
        content = str(payload.get("content") or "").strip()
        if not content:
            return {"error": "content must not be empty"}
        subject, account_id = runtime.resolve_chat_identity(payload)
        memory = runtime.active_chat_store().create_memory(
            subject=subject,
            account_id=account_id,
            content=content,
        )
        return runtime.memory_to_public_dict(memory)

    @runtime.app.patch("/api/memory/{memory_id}")
    def api_update_memory(memory_id: str, payload: dict[str, runtime.Any]) -> dict[str, runtime.Any]:
        subject, account_id = runtime.resolve_chat_identity(payload)
        memory = runtime.active_chat_store().update_memory(
            memory_id,
            subject=subject,
            account_id=account_id,
            content=str(payload["content"]).strip() if "content" in payload else None,
            status=str(payload["status"]) if "status" in payload else None,
        )
        if memory is None:
            return {"error": "memory not found", "memory_id": memory_id}
        return runtime.memory_to_public_dict(memory)

    @runtime.app.delete("/api/memory/{memory_id}")
    def api_delete_memory_forever(
        memory_id: str,
        subject: str | None = None,
        account_id: str | None = None,
    ) -> dict[str, runtime.Any]:
        resolved_subject, resolved_account_id = runtime.resolve_chat_identity(
            {"subject": subject, "account_id": account_id}
        )
        deleted = runtime.active_chat_store().delete_memory_forever(
            memory_id,
            subject=resolved_subject,
            account_id=resolved_account_id,
        )
        if not deleted:
            return {"error": "memory not found", "memory_id": memory_id}
        return {"deleted": True, "memory_id": memory_id}

    runtime.api_list_memories = api_list_memories
    runtime.api_create_memory = api_create_memory
    runtime.api_update_memory = api_update_memory
    runtime.api_delete_memory_forever = api_delete_memory_forever
