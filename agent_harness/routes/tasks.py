"""Durable task routes."""

import shutil

from fastapi import HTTPException


def register(runtime) -> None:
    @runtime.app.post("/api/tasks")
    def api_create_task(payload: dict[str, runtime.Any]) -> dict[str, runtime.Any]:
        mode = payload.get("mode", "research")
        prompt = payload.get("prompt") or payload.get("message") or ""
        context = payload.get("context")
        if not isinstance(context, dict):
            context = {}
        skill_id = payload.get("skill_id")
        if isinstance(skill_id, str) and skill_id:
            if runtime.skill_store.get_skill(skill_id) is None:
                raise HTTPException(status_code=400, detail="unknown skill_id")
            context["skill_id"] = skill_id
        subject, account_id = runtime.resolve_chat_identity(payload)
        context.setdefault("subject", subject)
        if account_id is not None:
            context.setdefault("account_id", account_id)
        task = runtime.task_store.create_task(mode=mode, prompt=str(prompt), context=context)
        runtime.task_store.append_event(
            task.id,
            event_type="task.queued",
            message=f"{task.mode.title()} task queued.",
            data={"mode": task.mode},
        )
        runtime.task_worker.submit(task.id)
        stored = runtime.task_store.get_task(task.id) or task
        return runtime.task_to_public_dict(stored)

    @runtime.app.get("/api/tasks")
    def api_list_tasks(limit: int = 50) -> dict[str, runtime.Any]:
        return {
            "tasks": [
                runtime.task_to_public_dict(task)
                for task in runtime.task_store.list_tasks(limit=limit)
            ]
        }

    @runtime.app.get("/api/tasks/{task_id}")
    def api_get_task(task_id: str) -> dict[str, runtime.Any]:
        task = runtime.task_store.get_task(task_id)
        if task is None:
            return {"error": "task not found", "task_id": task_id}
        return runtime.task_to_public_dict(task)

    @runtime.app.get("/api/tasks/{task_id}/artifact")
    def api_get_task_artifact(task_id: str) -> runtime.Response:
        for filename in ("poc-strategy-report.md", "deck-outline.md", "result.md"):
            path = runtime.ARTIFACT_DIR / task_id / filename
            if path.is_file():
                return runtime.Response(path.read_text(encoding="utf-8"), media_type="text/markdown")
        raise HTTPException(status_code=404, detail="artifact not found")

    @runtime.app.post("/api/tasks/{task_id}/cancel")
    def api_cancel_task(task_id: str) -> dict[str, runtime.Any]:
        try:
            task = runtime.task_store.request_cancel(task_id)
        except KeyError:
            return {"error": "task not found", "task_id": task_id}
        return runtime.task_to_public_dict(task)

    @runtime.app.delete("/api/tasks/{task_id}")
    def api_delete_task(task_id: str) -> dict[str, runtime.Any]:
        try:
            task = runtime.task_store.delete_task(task_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail="only terminal tasks can be deleted") from exc
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        if runtime.ARTIFACT_DIR is not None:
            shutil.rmtree(runtime.ARTIFACT_DIR / task_id, ignore_errors=True)
        return {"deleted": True, "task_id": task_id}

    @runtime.app.post("/api/tasks/{task_id}/retry")
    def api_retry_task(task_id: str) -> dict[str, runtime.Any]:
        try:
            task = runtime.task_store.retry_failed_task(task_id)
        except KeyError:
            return {"error": "task not found", "task_id": task_id}
        except ValueError:
            return {"error": "task is not failed", "task_id": task_id}
        runtime.task_worker.submit(task.id)
        stored = runtime.task_store.get_task(task.id) or task
        return runtime.task_to_public_dict(stored)

    @runtime.app.get("/api/tasks/{task_id}/events")
    def api_task_events(task_id: str) -> runtime.StreamingResponse:
        return runtime.StreamingResponse(
            task_event_stream_lines(task_id),
            media_type="text/event-stream",
        )

    def task_event_stream_lines(task_id: str):
        seen: set[str] = set()
        while True:
            task = runtime.task_store.get_task(task_id)
            if task is None:
                event = runtime.SseEvent(
                    event="task.error",
                    data=runtime.json.dumps({"error": "task not found", "task_id": task_id}),
                )
                yield from runtime.sse_response_lines(event)
                return
            for task_event in task.events:
                if task_event.id in seen:
                    continue
                seen.add(task_event.id)
                event = runtime.SseEvent(
                    event=task_event.type,
                    data=runtime.json.dumps(task_event.to_dict(), separators=(",", ":")),
                    event_id=task_event.id,
                )
                yield from runtime.sse_response_lines(event)
            if task.status in {"completed", "failed", "cancelled"}:
                return
            runtime.time.sleep(0.25)

    runtime.api_create_task = api_create_task
    runtime.api_list_tasks = api_list_tasks
    runtime.api_get_task = api_get_task
    runtime.api_get_task_artifact = api_get_task_artifact
    runtime.api_cancel_task = api_cancel_task
    runtime.api_delete_task = api_delete_task
    runtime.api_retry_task = api_retry_task
    runtime.api_task_events = api_task_events
    runtime.task_event_stream_lines = task_event_stream_lines
