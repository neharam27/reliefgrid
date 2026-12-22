# Convenience wrapper. Every target is mirrored in scripts/dev.ps1 for Windows.
COMPOSE := docker compose

.PHONY: up down logs migrate seed replay test-backend test-frontend pwa e2e eval loadtest fmt lint

up:
	$(COMPOSE) up -d --build --wait

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

migrate:
	$(COMPOSE) run --rm migrate

seed:
	$(COMPOSE) run --rm api python -m scripts.seed

# A simulated flood night against the running stack, three minutes long. Watch /coord.
replay:
	$(COMPOSE) exec api python -m scripts.simulate_flood

test-backend:
	cd backend && uv run pytest

test-frontend:
	cd frontend && pnpm test

# The built app with its service worker, to try offline mode: http://localhost:4173
pwa:
	cd frontend && pnpm build && pnpm preview

e2e:
	cd frontend && pnpm e2e

eval:
	cd backend && uv run python -m ai.eval.run_eval --provider fake

# 10 minutes of load against its own stack, then the checks. Other scenarios: loadtest/run.py
loadtest:
	python loadtest/run.py baseline

fmt:
	cd backend && uv run ruff format . && uv run ruff check --fix .

lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
