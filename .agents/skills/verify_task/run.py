from __future__ import annotations

import json
import subprocess
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from task_state import (
    active_verification_command,
    checkpoint_paths,
    complete_active_task,
    load_session,
    regenerate_active_task,
    test_command,
    validate_completed_session,
    validate_scheduler,
    write_session,
)

ROOT = Path(__file__).resolve().parents[3]
FEEDBACK_DIR = ROOT / ".agents" / "feedback"
ERROR_LOG = FEEDBACK_DIR / "error.log"
COMMIT_MESSAGE = "harness: automated checkpoint for completed task"


def main() -> int:
    try:
        session = load_session(ROOT)
        validate_scheduler(session)
        test_result = run_command(active_verification_command(session, ROOT))
        if test_result.returncode != 0:
            write_failure_log(test_result)
            return test_result.returncode

        clear_error_log()
        if session.get("active_task_id") is None:
            validate_completed_session(session)
            regenerate_active_task(session, ROOT)
        else:
            complete_active_task(session, ROOT)
        write_session(session, ROOT)

        run_command(["git", "add", *checkpoint_paths(session, ROOT)], check=True)
        run_command(["git", "commit", "-m", COMMIT_MESSAGE], check=True)
        return 0
    except Exception:
        write_exception_log()
        return 1


def run_command(command: str | list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    shell = isinstance(command, str)
    result = subprocess.run(
        command,
        cwd=ROOT,
        shell=shell,
        text=True,
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            f"Command failed with exit code {result.returncode}: {format_command(command)}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result


def format_command(command: str | list[str]) -> str:
    if isinstance(command, str):
        return command
    return " ".join(command)


def write_failure_log(result: subprocess.CompletedProcess[str]) -> None:
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    ERROR_LOG.write_text(
        "\n".join(
            [
                f"captured_at={datetime.now(timezone.utc).isoformat()}",
                f"command={format_command(test_command())}",
                f"exit_code={result.returncode}",
                "",
                "[stdout]",
                result.stdout,
                "[stderr]",
                result.stderr,
            ]
        ),
        encoding="utf-8",
    )


def clear_error_log() -> None:
    if ERROR_LOG.exists():
        ERROR_LOG.unlink()


def write_exception_log() -> None:
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    ERROR_LOG.write_text(
        "\n".join(
            [
                f"captured_at={datetime.now(timezone.utc).isoformat()}",
                "runner_exception=true",
                "",
                traceback.format_exc(),
            ]
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())
