# Convenience wrapper. Every target is mirrored in scripts/dev.ps1 for Windows.
COMPOSE := docker compose

.PHONY: up down logs migrate seed test-backend test-frontend pwa e2e eval fmt lint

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

# The built app with its service worker, to try offline mode: http://localhost:4173
pwa:
	cd frontend && pnpm build && pnpm preview

e2e:
	cd frontend && pnpm e2e

eval:
	cd backend && uv run python -m ai.eval.run_eval --provider fake

fmt:
	cd backend && uv run ruff format . && uv run ruff check --fix .

lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
