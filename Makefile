PY := .venv/bin/python
PORT ?= 8000
export LLM_MODE ?= mock

.PHONY: dev install seed test reset mcp ollama validator

dev: install seed            ## one command: install, seed, start API + UI on http://localhost:$(PORT)
	cd backend && ../$(PY) -m uvicorn app:app --port $(PORT) --reload

install:
	@test -d .venv || python3 -m venv .venv
	@$(PY) -m pip install -q -r requirements.txt

seed:
	cd backend && ../$(PY) seed_legacy.py

test:
	cd backend && ../$(PY) -m pytest -q

reset:                       ## clear rule store, runs and audit log
	rm -f backend/data/bridge.sqlite

mcp:                         ## run the MCP server on stdio
	cd backend && ../$(PY) mcp_server.py

ollama:                      ## start with the local LLM instead of the mock
	$(MAKE) dev LLM_MODE=ollama
