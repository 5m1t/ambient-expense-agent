# ============================================================
# Ambient Expense Approval Agent — Local Development Makefile
# ============================================================
# Prerequisites: uv (https://docs.astral.sh/uv/)
#
# Usage:
#   make install      — sync dependencies into .venv
#   make playground   — launch the ADK web UI at http://localhost:8000
#   make test         — run the full pytest suite
#   make lint         — run ruff, codespell and ty checks
# ============================================================

AGENT_DIR   := expense_agent
PLAYGROUND_PORT := 8000

# Detect shell (use PowerShell-compatible syntax where needed)
UV := uv

.PHONY: install playground test lint

## install: sync all runtime + dev dependencies into .venv
install:
	$(UV) sync --dev

## playground: launch the ADK web UI (http://localhost:$(PLAYGROUND_PORT))
##
## The server loads expense_agent/ as the agent package.
## --reload-agents watches for code changes and hot-reloads without restart.
## --session_service_uri=memory:// keeps sessions in-process (no DB needed).
playground:
	$(UV) run adk web \
		--port $(PLAYGROUND_PORT) \
		--session_service_uri memory:// \
		--reload_agents \
		$(AGENT_DIR)

## start-service: start the local Pub/Sub web service on port 8080
start-service:
	$(UV) run uvicorn expense_agent.web_service:app --host 0.0.0.0 --port 8080 --reload

## test: run all integration + unit tests
test:
	$(UV) run pytest

## lint: run ruff check + format + codespell + ty type-check
lint:
	$(UV) run agents-cli lint

## generate-traces: generate agent traces locally using generate_traces.py
generate-traces:
	$(UV) run python tests/eval/generate_traces.py

## grade: score the generated traces using custom LLM-as-judge metrics
grade:
	$(UV) run agents-cli eval grade --traces artifacts/traces/generated_traces.json --config tests/eval/eval_config.yaml
