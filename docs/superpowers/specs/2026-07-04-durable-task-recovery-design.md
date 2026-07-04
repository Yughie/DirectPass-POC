# Durable Task Recovery Design

## Purpose

DirectPass already has a durable task runtime for research and code-generation jobs. This feature makes that runtime more trustworthy for long-running work by adding restart recovery, attempt tracking, and explicit retry behavior.

The design does not attempt to resume an interrupted ChatGPT SSE stream. Instead, the local task store remains the source of truth, and unfinished work is rerun from the saved task prompt and context.

## Scope

This feature adds recovery and retry control to the existing durable task layer:

- persist attempt metadata on each task
- recover queued and stale running tasks when the backend starts
- retry provider failures while attempts remain
- expose an explicit retry endpoint for failed tasks
- preserve existing chat streaming and task dashboard behavior

This feature does not add planner/executor phases, browser research, citations, write-capable code tools, or approval execution.

## Task Metadata

Each task record will include:

- `attempt_count`: number of execution attempts already started
- `max_attempts`: maximum automatic attempts before terminal failure
- `started_at`: timestamp for the latest attempt start
- `completed_at`: timestamp for terminal completion, failure, or cancellation where applicable

Older task records without these fields must still load successfully. Defaults are `attempt_count = 0`, `max_attempts = 2`, and `started_at` / `completed_at = null`.

## Recovery Behavior

On backend startup, the app will ask the durable task store for recoverable tasks:

- `queued` tasks stay `queued` and are submitted to the worker
- `running` tasks are treated as stale, moved back to `queued`, receive a `task.recovered` event, and are submitted
- `waiting_for_approval` tasks remain paused
- `completed`, `failed`, and `cancelled` tasks remain terminal

This behavior favors honest local recovery over pretending an upstream stream can be resumed.

## Retry Behavior

When a worker starts a task attempt, it increments `attempt_count`, sets `started_at`, sets the status to `running`, and emits `task.started`.

If the provider fails before completion:

- if `attempt_count < max_attempts`, the task returns to `queued`, receives `task.retry_scheduled`, and is submitted again
- if attempts are exhausted, the task becomes `failed`, stores the error, sets `completed_at`, and emits `task.failed`

If the provider succeeds, the task becomes `completed`, stores the final answer and latest response id, sets `completed_at`, and emits `task.completed`.

## Manual Retry API

The backend will add:

`POST /api/tasks/{task_id}/retry`

Only failed tasks can be retried. A retry request clears `error`, moves the task to `queued`, clears `completed_at`, emits `task.retry_requested`, and submits the task to the worker.

Retrying completed, cancelled, running, queued, or waiting-for-approval tasks is rejected with a clear error response.

## Testing

Tests will cover:

- task records persist and reload attempt metadata
- older records load with default attempt metadata
- recovery submits queued tasks and requeues stale running tasks
- recovery ignores waiting-for-approval and terminal tasks
- worker retries provider failures while attempts remain
- worker marks tasks failed after attempts are exhausted
- retry API requeues failed tasks and rejects non-failed tasks

The verification command is `.\make.bat test`.

