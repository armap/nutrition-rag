# Use the project's virtual environment when present; CI uses its own Python.
PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python; fi)
NPM ?= npm

.PHONY: setup dev dev-backend dev-frontend db-up db-migrate e2e check test backend-test frontend-test typecheck lint build

# Idempotent from-scratch bootstrap. Safe to re-run; never overwrites .env.
setup:
	@if [ ! -x .venv/bin/python ]; then \
		if command -v python3.14 >/dev/null 2>&1; then \
			python3.14 -m venv .venv; \
		else \
			python3 -m venv .venv; \
		fi; \
	fi
	.venv/bin/python -m pip install -e . pytest httpx
	$(NPM) --prefix frontend ci
	@if [ ! -f .env ]; then cp .env.example .env; fi
	$(MAKE) check

# Optional local Postgres + pgvector (requires Docker).
db-up:
	docker compose up -d db

# Apply additive migrations using DATABASE_URL from the environment or .env.
db-migrate:
	@set -a; [ ! -f .env ] || . ./.env; set +a; \
	$(PYTHON) -m db.migrations.run

# Run backend and frontend dev servers together (Ctrl-C stops both).
dev:
	@$(MAKE) dev-backend & backend_pid=$$!; \
	$(MAKE) dev-frontend & frontend_pid=$$!; \
	trap 'kill $$backend_pid $$frontend_pid 2>/dev/null || true' INT TERM; \
	wait

# Loads .env (if present), applies migrations when DATABASE_URL is set, serves :8000.
dev-backend:
	@set -a; [ ! -f .env ] || . ./.env; set +a; \
	if [ -n "$$DATABASE_URL" ]; then $(PYTHON) -m db.migrations.run || echo "Warning: migrations failed; start local Postgres with 'make db-up'"; fi; \
	$(PYTHON) -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

dev-frontend:
	$(NPM) --prefix frontend run dev -- --host 127.0.0.1 --port 5173

# Dispatch the required GitHub e2e check for the current branch (ARGS="--wait" / "--skip --wait").
e2e:
	@set -a; [ ! -f .env ] || . ./.env; set +a; \
	$(PYTHON) scripts/trigger_e2e.py $(ARGS)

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
