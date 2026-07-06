# Task Breakdown Ledger Design

## Context

DirectPass currently has two task concepts that do not fully cooperate:

- durable UI/API tasks in `.agents/state/directpass_tasks.json`
- repository implementation tasks in `.agents/tasks/*.json`, coordinated by `.agents/state/session_map.json`

The repository ledger enforces WIP=1 and is compatible with verified, incremental implementation. The durable task flow can accept a broad code request, but today it stores that request as one large task and asks the model for an implementation approach. That makes broad requests too coarse and works against the repository harness.

This design adds a proposal-first planning layer so a broad implementation request can be decomposed into small repository tasks before the real ledger is modified.

## Goals

- Turn broad code requests into a proposed sequence of small repository tasks.
- Require user approval before writing `.agents/tasks/*.json` or updating scheduler state.
- Preserve the repository WIP=1 rule: only one generated task may be activated.
- Keep proposal generation non-invasive and recoverable.
- Reuse the existing verification flow after tasks are approved.

## Non-Goals

- Do not automatically execute generated repository tasks.
- Do not replace the durable task runner.
- Do not build a full task editor in the first implementation.
- Do not silently repair malformed model output beyond simple normalization.
- Do not allow approval while another repository task is active.

## Architecture

Add a repository task planning layer beside the existing durable task system.

The durable task system remains responsible for long-running UI/API work tracked in `.agents/state/directpass_tasks.json`. The new planning layer owns proposal creation, proposal storage, validation, and approved writes into the repository ledger.

The high-level flow is:

1. A user submits a broad code request in planning mode.
2. The backend creates a task-breakdown proposal, not live repository tasks.
3. The proposal is stored in `.agents/state/task_proposals.json`.
4. The user reviews the proposal.
5. On approval, the backend writes `.agents/tasks/*.json`, updates `.agents/state/session_map.json`, and regenerates `.agents/state/active_task.json`.

Proposal generation is non-invasive. Approval is the only operation that changes the WIP=1 ledger.

## Components

### Task Planner Module

Add `src/directpass_harness/task_planner.py`.

It owns:

- proposal dataclasses or typed dictionaries
- proposal validation
- task id and slug generation
- safe path normalization
- conversion from proposed task data into `.agents/tasks/*.json` payloads
- ledger approval logic

The planner should be usable from tests without running FastAPI.

### Proposal Store

Add a JSON-backed store at `.agents/state/task_proposals.json`.

It stores proposal records with:

- `id`
- `status`: `draft`, `approved`, `failed`, or `rejected`
- `prompt`
- `created_at`
- `updated_at`
- `tasks`
- `error`
- `approved_at`

Rejected and failed proposals remain in the file for traceability. No delete workflow is needed in the first version.

### API Endpoints

Add proposal endpoints to `agent_harness/app.py`:

- `POST /api/task-proposals`
- `GET /api/task-proposals/{proposal_id}`
- `POST /api/task-proposals/{proposal_id}/approve`

`POST /api/task-proposals` creates and stores a draft proposal from a broad code request. The backend asks the model for strict JSON and validates it before saving.

`POST /api/task-proposals/{proposal_id}/approve` writes the approved proposal into the repository ledger only when no active repository task exists.

### UI Review Surface

The Tasks page should show task proposals separately from durable task runs.

The first implementation needs only enough UI to:

- show the generated task breakdown
- show proposal status or error
- approve a draft proposal

Editing proposed tasks can be deferred. Approval accepts the generated proposal exactly as displayed.

## Data Flow

### Proposal Creation

1. The user submits a code request with `planning_mode: "repo_ledger"`.
2. The backend builds a planning prompt that requests strict JSON.
3. The model returns a list of small repository tasks.
4. The backend parses and validates the JSON.
5. The backend stores a `draft` proposal with the original prompt and generated tasks.
6. The UI displays the proposal for review.

Each generated task must contain:

- `id`
- `title`
- `goal`
- `requirements`
- `allowed_paths`
- `verification_command`
- `acceptance_criteria`
- `notes`

Tasks should be small enough that one task touches only a focused file set, has one verification command, and can be completed in a single implementation pass.

### Approval

1. The backend reloads the proposal.
2. It refuses approval if the proposal is not `draft`.
3. It refuses approval if `.agents/state/session_map.json.active_task_id` is not `null`.
4. It validates all proposed tasks again against current repository state.
5. It writes each task into `.agents/tasks/*.json`.
6. It appends compact entries to `.agents/state/session_map.json`.
7. It marks the first generated task `activated` and all later generated tasks `pending`.
8. It writes `.agents/state/active_task.json` from the activated task.
9. It marks the proposal `approved` and records `approved_at`.

The approval operation validates everything before writing. If validation fails, the proposal remains draft or becomes failed, and the existing ledger is left unchanged.

## Validation And Guardrails

The planner rejects or fails a proposal when:

- model output is not valid JSON
- the top-level proposal shape is wrong
- any task is missing required fields
- `requirements`, `allowed_paths`, `verification_command`, or `acceptance_criteria` is empty
- task ids collide with existing `.agents/tasks/*.json`
- generated ids are duplicated inside the proposal
- any `allowed_paths` points outside the repository
- any `allowed_paths` includes protected state; the protected path list starts with `.agents/state/auth_tokens.json`
- approval is requested while another repository task is active
- approval is requested for an already approved, rejected, or failed proposal

The planner may normalize simple whitespace and slash differences. It should not silently invent missing fields or restructure invalid model output.

## Testing

Add focused backend coverage for:

- valid multi-task proposal validation
- rejection of missing fields
- rejection of unsafe paths
- rejection of duplicate or colliding task ids
- approval with no active task writes task files
- approval appends compact scheduler entries
- approval activates only the first generated task
- approval regenerates `active_task.json`
- approval while a task is active fails without modifying the ledger
- API creation, lookup, and approval responses

Add light frontend coverage that the Tasks page exposes a proposal review and approval path.

The implementation verification command should be:

```powershell
.\make.bat test
```

## Acceptance Criteria

- Broad code requests can produce a stored task proposal without modifying the repository task ledger.
- A proposal cannot be approved while a repository task is active.
- Approving a valid proposal writes small task files and scheduler entries.
- Exactly one generated repository task is activated after approval.
- Later generated tasks are pending.
- `active_task.json` mirrors the activated generated task.
- Invalid proposals fail clearly and do not corrupt repository state.
- Existing durable task behavior remains compatible.
