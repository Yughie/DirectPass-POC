# verify_task

Use this skill to verify exactly one task from `.agents/state/session_map.json`.

## Purpose

The skill enforces the repository WIP limit by reading the active task, running its declared verification hook, and updating persistent state only when the hook succeeds.

## Execution

Run:

```bash
python .agents/skills/verify_task/verify_task.py F01
```

If no task id is supplied, the script verifies `active_task_id`.

## Behavior

- Reads `.agents/state/session_map.json`.
- Refuses to verify a task that is not the active task.
- Runs the task's `verification_command`.
- On success, sets task `status` to `completed`, writes `last_verified_at`, recalculates `verified_completion_rate`, and activates the next pending task if one exists.
- On failure, preserves stdout, stderr, exit code, command, and timestamp in `.agents/feedback/`.
