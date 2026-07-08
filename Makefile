.PHONY: setup test frontend-build dev check require-uv require-venv

UV ?= uv
UV_CACHE_DIR ?= .uv-cache
UV_RUN = $(UV) run --locked --no-sync

UV_CMD = UV_CACHE_DIR=$(UV_CACHE_DIR) $(UV)
UV_RUN_CMD = UV_CACHE_DIR=$(UV_CACHE_DIR) $(UV_RUN)

require-uv:
	@$(UV_CMD) --version >/dev/null 2>&1 || { echo "uv is required. Install it, then run 'make setup'."; exit 1; }

require-venv: require-uv
	@test -d .venv || { echo "Project environment missing. Run 'make setup' first."; exit 1; }

setup: require-uv
	$(UV_CMD) sync --group dev

test: require-venv
	PYTHONPATH=src $(UV_RUN_CMD) python -m unittest discover -s tests -p "test_*.py"

frontend-build:
	cd frontend && npm run build

dev: require-venv
	@set -e; \
	trap 'kill 0' INT TERM EXIT; \
	PYTHONPATH=src $(UV_RUN_CMD) python -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000 & \
	PYTHONPATH=src $(UV_RUN_CMD) python -m uvicorn agent_harness.app:auth_listener_app --host localhost --port 1455 & \
	cd frontend && VITE_API_ORIGIN=http://127.0.0.1:8000 npm run dev -- --port 5173 & \
	wait

check: test frontend-build
