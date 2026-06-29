.PHONY: setup test dev check

PYTHON ?= python

setup:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -p "test_*.py"

dev:
	@set -e; \
	trap 'kill 0' INT TERM EXIT; \
	PYTHONPATH=src $(PYTHON) -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000 & \
	PYTHONPATH=src $(PYTHON) -m uvicorn agent_harness.app:auth_listener_app --reload --host 127.0.0.1 --port 1455 & \
	cd frontend && VITE_API_ORIGIN=http://127.0.0.1:8000 npm run dev -- --port 5173 & \
	wait

check:
	$(PYTHON) .agents/skills/verify_task/run.py
