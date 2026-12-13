# Convenience wrapper. Every target is mirrored in scripts/dev.ps1 for Windows.
COMPOSE := docker compose

.PHONY: up down logs migrate seed test-backend test-frontend e2e eval replay fmt lint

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

test-backend:
	cd backend && uv run pytest

test-frontend:
	cd frontend && pnpm test

e2e:
	cd frontend && pnpm e2e

eval:
	cd backend && uv run python -m ai.eval.run_eval --provider fake

replay:
	cd backend && uv run python -m scripts.simulate_flood

fmt:
	cd backend && uv run ruff format . && uv run ruff check --fix .

lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
