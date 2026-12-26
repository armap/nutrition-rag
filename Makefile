PYTHON ?= python
NPM ?= npm

.PHONY: check test backend-test frontend-test typecheck lint build

# Complete CI/local verification gate.
check: test typecheck lint build

test: backend-test frontend-test

backend-test:
	$(PYTHON) -m pytest -q

frontend-test:
	$(NPM) --prefix frontend test

# TypeScript type checking without producing a production bundle.
typecheck:
	$(NPM) --prefix frontend run typecheck

# Frontend ESLint checks. Python linting is not configured yet.
lint:
	$(NPM) --prefix frontend run lint

# Production frontend build (includes the Vite production compilation).
build:
	$(NPM) --prefix frontend run build
