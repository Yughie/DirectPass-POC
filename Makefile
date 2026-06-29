.PHONY: setup test dev check

PYTHON ?= python

setup:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -p "test_*.py"

dev:
	$(PYTHON) -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000

check:
	$(PYTHON) .agents/skills/verify_task/verify_task.py F01
