# Agent Operating Parameters

This repository is governed by a five-subsystem harness: Instructions, Tools, Environment, State, and Feedback.

## Absolute Work-In-Progress Limit

- WIP is exactly `1`.
- Only the task identified by `.agents/state/session_map.json.active_task_id` may be modified.
- After reading this file, read `.agents/state/active_task.json` for the current task brief. Use `.agents/state/session_map.json` only as the compact scheduler.
- Do not begin, pre-stage, or partially implement another task while an active task is unresolved.

## File Modification Boundaries

- Modify only files directly required for the active task.
- Adjacent file modification, opportunistic cleanup, broad formatting, and unrelated refactoring are banned during an active task.
- If an unexpected dependency requires touching an adjacent file, document the reason in the task notes before editing.

## Verification Gate

- Run the active task's `verification_command` before marking it complete.
- Do not switch tasks until verification exits with code `0`.
- If verification fails, preserve the failure output in `.agents/feedback/` and keep the task active.

## State Discipline

- `.agents/state/session_map.json` is the persistent task ledger.
- `.agents/state/session_map.json` must stay compact: task id, status, task_ref, and verification timestamps only.
- Detailed task requirements live in `.agents/tasks/*.json`; `.agents/state/active_task.json` mirrors only the active task.
- Exactly one task may have status `activated`.
- Completed tasks must include a non-null `last_verified_at` timestamp.
