# DirectPass POC Status

## What now works

- Local FastAPI + React DirectPass POC runs with ChatGPT PKCE auth, streaming chat, persisted sessions, pinned memory, and durable tasks.
- Durable tasks persist queued/running/completed state and event history to `.directpass/state/directpass_tasks.json` in the app, or any `FileTaskStore` path in tests.
- Startup recovery requeues interrupted `running` tasks and resubmits queued tasks.
- The recovery proof test demonstrates an interrupted in-progress task being reloaded from disk, recovered, resumed by a fresh worker, and completed with a final answer.

## Recovery proof command

```sh
PYTHONPATH=src python -m unittest tests.test_durable_tasks.DurableTaskTest.test_recovered_running_task_resumes_from_store_and_completes
```

Windows/project fallback:

```powershell
.\make.bat test
```

## Still prototype-level

- Recovery reruns unfinished tasks from saved prompt/context; it does not resume a broken upstream SSE stream mid-token.
- Durable tasks use one local background worker lane, not a production queue.
- Task storage is local JSON, not a multi-user database.
- Tool-call execution, scheduling, and production deployment are intentionally out of scope for this POC.
