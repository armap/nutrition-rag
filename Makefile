PYTHON ?= .venv/bin/python
NPM ?= npm

.PHONY: check test backend-test frontend-test typecheck lint

# Complete local verification gate.
check: test typecheck lint

test: backend-test frontend-test

backend-test:
	$(PYTHON) -m pytest -q

frontend-test:
	$(NPM) --prefix frontend test

# TypeScript type checking (without producing a production bundle).
typecheck:
	$(NPM) --prefix frontend run typecheck

# Frontend linting. Python linting is not configured yet.
lint:
	$(NPM) --prefix frontend run lint
