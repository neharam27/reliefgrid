# Progress log

One line per finished task. Gate output is pasted at the end of each phase.

## Phase 0: repo bootstrap

- 0.1 to 0.5: repository, docs skeleton, pre-commit, `.env.example`, Makefile and `scripts/dev.ps1`.
  Targets that need code from later phases (frontend, eval, replay) exist but cannot run yet.

## Phase 1: foundations

- 1.1 Postgres 16 + PostGIS + pgvector image, compose services for db, redis and ElasticMQ with healthchecks.
- 1.2 FastAPI skeleton: settings, JSON logs with trace_id, problem+json errors, healthz/readyz/metrics, non-root image.
- 1.3 Models for every table and the initial migration; up, down, up and model drift tested on a real container.
- 1.4 Test harness on real Postgres, Redis and ElasticMQ containers, factories and `as_role`.
- 1.5 Auth: register, login, refresh with rotation and reuse detection, logout, me, role guard.
- 1.6 Chennai gazetteer: 101 places with Tamil aliases; coordinates compared with OpenStreetMap.
- 1.7 Idempotent demo seed: 3 organizations, 28 accounts (25 volunteers), 20 camps with stock, 40 requests.
- 1.8 Access matrix over every route: anonymous gets 401, disallowed roles get 403, unlisted public routes fail the build.
