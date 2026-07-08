# AI Contributor Guide

## Purpose

This document is the operating guide for AI contributors working in this repository. It is intended for Codex, ChatGPT, Claude, Gemini, and other coding agents.

Use it to reduce implementation mistakes, navigate the repository efficiently, standardize AI-generated changes, and keep documentation aligned with architecture and workflow changes. Keep this file concise: it should route agents to the right sources, not duplicate the deeper technical detail in `README.md`, `README.ai.md`, `docs/`, `specs/`, or `notes/`.

## Core Working Principles

- Work only on the task requested by the user.
- Prefer incremental, focused changes over broad rewrites.
- Follow existing project conventions before introducing new patterns.
- Reuse existing code, tests, and helpers before creating new abstractions.
- Avoid speculative implementations and unrequested features.
- Never refactor unrelated code unless the user explicitly asks for it.
- Keep implementation, tests, and documentation synchronized when behavior changes.

## Version Control

Unless instructed otherwise:

- Do not create commits automatically.
- Stage only files modified for the current task.
- Suggest an appropriate commit message after successful verification.
- Only create a commit if:
  - the user explicitly requests it, or
  - repository policy requires automatic commits.

Never commit failing or partially completed work.

## Workflow

1. Read the user's request and identify the smallest relevant part of the repository.
2. Inspect existing code paths, tests, and documentation before editing.
3. Trace the execution flow from entry point to dependencies before changing behavior.
4. Make the minimal file changes required for the task.
5. Update or add tests when behavior changes.
6. Run the appropriate verification command.
7. Report what changed, what was verified, and any remaining risk.

Keep work focused on one user-requested task at a time unless the user explicitly asks for parallel or independent work. Do not pre-stage, partially implement, or prepare unrelated tasks.

## Repository Navigation

| Path | Role | Use It For |
| --- | --- | --- |
| `agent_harness/` | FastAPI app entry point and route wiring. | Backend API behavior and application orchestration. |
| `src/directpass_harness/` | Reusable backend modules. | Shared backend logic used by the app entry point. |
| `tests/` | Python test suite. | Coverage for backend behavior, API contracts, commands, and dashboard expectations. |
| `frontend/` | React/Vite frontend project. | Browser UI, frontend dependencies, and build configuration. |
| `frontend/src/` | Main frontend source. | Component, style, and browser API-call changes. |
| `docs/` | Design and planning documentation. | Deeper architecture or implementation context. |
| `specs/` | Product and API specifications. | Stable contracts and externally relevant behavior. |
| `notes/` | Feature notes. | Recent feature context and task-specific background. |
| Root config files | Setup, dependency, and command definitions. | `pyproject.toml`, `uv.lock`, `Makefile`, `make.bat`, `.python-version`, `.gitignore`. |
| `README.md` | Human-facing setup and usage guide. | User setup, run instructions, ports, and common commands. |
| `README.ai.md` | Compact AI/tooling setup contract. | Agent setup, services, and verification commands. |
| `.agents/` | Internal harness state and legacy automation files. | Only when explicitly required by a task or when maintaining the internal harness. |

Generated or environment directories such as `.venv/`, `.uv-cache/`, `.worktrees/`, `directpass_agent_harness.egg-info/`, and `__pycache__/` should not be edited for feature work.

## Context Routing

- For backend/API behavior, inspect `agent_harness/`, `src/directpass_harness/`, `tests/`, and `pyproject.toml`.
- For frontend/UI behavior, inspect `frontend/`, especially `frontend/package.json`, `frontend/src/App.jsx`, and `frontend/src/styles.css`.
- For project commands, prefer `make.bat` on Windows and `Makefile` on POSIX shells.
- For product and development context, inspect `README.md`, `README.ai.md`, `docs/`, `specs/`, and `notes/`.
- For legacy harness state, inspect `.agents/` only when the task explicitly requires it.

## Architecture Awareness

Before modifying behavior, understand the execution flow:

- Identify the user-facing or API entry point first.
- Trace calls into supporting modules before editing shared logic.
- Inspect nearby tests to understand existing contracts.
- Follow established naming, error handling, persistence, and response-shaping patterns.
- Avoid duplicate implementations when an existing helper or module already owns the responsibility.
- If a behavior crosses backend and frontend boundaries, verify both sides of the contract.

## Feature Implementation Guide

Use this table to choose a first stop. Follow the code and linked documentation from there instead of treating this file as an exhaustive map.

| Change Needed | Inspect First |
| --- | --- |
| Backend API behavior | `agent_harness/`, `src/directpass_harness/`, `tests/` |
| Frontend UI behavior | `frontend/src/`, `frontend/package.json`, relevant tests |
| Authentication or account connection | `agent_harness/`, `src/directpass_harness/`, `tests/`, then `README.md` or `README.ai.md` if setup behavior changes |
| Durable tasks or long-running state | `agent_harness/`, `src/directpass_harness/`, `tests/`, then related `docs/` or `notes/` |
| Configuration or tooling | Root config files, `Makefile`, `make.bat`, `README.ai.md` |
| Product/API contract | `specs/`, `README.md`, relevant backend/frontend entry points |
| Documentation-only change | The target doc plus any linked source it summarizes |

## File Modification Boundaries

- Modify only files directly required for the current request.
- Avoid opportunistic cleanup, broad formatting, and unrelated refactoring.
- If an adjacent file must be changed, make the reason clear in the work summary.
- Preserve user changes already present in the working tree.
- Do not edit generated dependency or cache directories for normal feature work.

## Verification

Use the narrowest verification command that proves the change, then run broader verification when the change crosses boundaries.

| Change Type                            | Command                                                                   |
| -------------------------------------- | ------------------------------------------------------------------------- |
| Backend/Python changes                 | `.\make.bat test` on Windows, or `make test` on POSIX                     |
| Frontend changes                       | `npm run build` from `frontend/`                                          |
| Frontend build through project tooling | `.\make.bat frontend-build` on Windows, or `make frontend-build` on POSIX |
| Cross-cutting changes                  | `.\make.bat check` on Windows, or `make check` on POSIX                   |

`.\make.bat check` and `make check` are the broad verification gates. They run backend tests plus the frontend production build.

If verification cannot be executed or fails, clearly report:

- what command was attempted
- what failed
- the important error output
- remaining risk from incomplete verification

## Documentation Maintenance

When implementation changes affect architecture, behavior, setup, commands, or developer workflows, update the relevant documentation before considering the task complete.

Common documentation targets include:

- `README.md` for human setup, usage, ports, and run instructions
- `README.ai.md` for AI/tooling setup contracts and verification commands
- `AGENTS.md` for contributor workflow and repository navigation
- `docs/` for durable architecture, plans, and design records
- `specs/` for API or product contracts
- `notes/` for feature-specific development context

Do not duplicate volatile implementation details across multiple documents unless the task requires it. Prefer stable responsibilities, entry points, and commands.

## Completion Checklist

- Requirements implemented.
- Minimal file changes made.
- Existing conventions followed.
- Tests updated if needed.
- Appropriate verification completed.
- Documentation updated if behavior, architecture, setup, or workflow changed.
- No unrelated modifications introduced.
- Remaining risks or unverified items reported.

## Future Maintainability

Keep this guide stable as the project grows. Prefer repository responsibilities, entry points, and verification commands over line-level implementation details that may change frequently.

When new major directories, services, or workflows are added, update this document so future AI contributors can route context correctly without guessing.
