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

## POC Strategy Planner Milestone 0

### Goal

Generate a POC Strategy Report from pasted client notes using a DirectPass skill.

### Existing Capability Confirmation

- The existing durable task flow persists and executes the pasted prompt.
- The existing `skill_id` flow loads a local skill and injects its instructions into the task request.
- The existing task worker saves the final answer as a Markdown artifact.
- These paths are sufficient for Milestone 0; no new architecture is needed.

### In Scope

- One skill: `poc-strategy-planner`
- Text input pasted by user
- Durable task execution
- Markdown artifact output
- Fake/sanitized demo data

### Out of Scope

- PowerPoint generation
- PDF export
- Full POC/code generation
- Upload parsing
- Skill marketplace
- Visual workflow builder
- Automatic multi-step pipeline

### Next Milestone

Create `.directpass/skills/poc-strategy-planner/SKILL.md`.

## POC Strategy Planner Milestone 2

- Added a fake/sanitized demo input scenario for a support AI assistant.
- Intended for manual or API testing with `poc-strategy-planner`.
- No production code changed.

## POC Strategy Planner Milestone 3

- Added backend coverage for skill listing, task creation with `poc-strategy-planner`, and unknown skill rejection; existing skill artifact coverage was reused.
- Passed: `PYTHONPATH=src python -m unittest tests.test_skills tests.test_state_api tests.test_durable_tasks` (46 tests).

## POC Strategy Planner Milestone 4

- Planner tasks now write `poc-strategy-report.md`; other tasks retain `result.md`, and the artifact API serves both.
- Passed: `PYTHONPATH=src python -m unittest tests.test_durable_tasks tests.test_state_api` (45 tests).

## POC Strategy Planner Milestone 5

- Added the planner to the existing task form so users can paste client context, run a research task, and see its task detail.
- Passed: `PYTHONPATH=src python -m unittest tests.test_frontend_dashboard.FrontendDashboardTest.test_task_dashboard_defines_durable_task_controls` (1 test) and `cd frontend && npm run build`.

## POC Strategy Planner Milestone 6

- Completed task details now identify and open `poc-strategy-report.md` for planner tasks and `result.md` for other tasks; the existing Markdown artifact API remains the browser reader.
- Passed: targeted frontend and artifact API tests (1 each), plus `cd frontend && npm run build`.

## POC Strategy Planner Milestone 6.5

- Tested POC Strategy Planner from the frontend using the fake support AI assistant scenario.
- Task completed successfully.
- Artifact opened as `poc-strategy-report.md`.
- Report followed the expected POC Strategy Report structure.
- Output was acceptable for continuing to downstream material generation.
- No production code changed.
- No tests run for this note-only update.

## POC Strategy Planner Milestone 7

- Added `poc-deck-outline`, which turns a reviewed POC Strategy Report into a ten-slide Markdown deck outline saved as `deck-outline.md`; planner and other task artifact names remain unchanged.
- Added the skill to the existing frontend task flow without automatic chaining, PPTX, PDF, visual design, or new dependencies.
- Passed: 5 targeted backend/frontend contract tests and `cd frontend && npm run build`.
