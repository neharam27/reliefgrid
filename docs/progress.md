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
- 1.8+ Review fix: a blank body token on a cookie refresh returned the new refresh token; now covered by a test.

### Phase 1 gate (2026-12-13, Windows 11, Docker Desktop): passed

```text
docker compose down -v; docker compose up -d --build --wait
  db, redis, elasticmq, api   healthy
  migrate                     exited 0
alembic current               0001 (head)
python -m scripts.seed (x2)   3 organizations, 28 users, 25 volunteer profiles,
                              20 camps, 80 inventory rows, 40 help requests (same both runs)
GET /readyz                   database ok, redis ok, queue ok
ruff check / format / mypy    clean (53 source files)
pytest                        69 passed, 96% line and branch coverage
pre-commit run --all-files    passed
```

## Phase 2: core request flow without AI

- 2.1 to 2.3 Queue client, durable intake (form, signed webhooks, public status) and Redis rate limiting.
- 2.4 and 2.5 Worker with no-AI pipeline and dead-letter watch, plus sweeper; both run as compose services (ADR-009, ADR-010).
- 2.6 to 2.10 Request search and nearby, status rules, atomic claim, audit trail, live events and failed-message retry. Contact numbers are hidden from volunteers who have not claimed.
- 2.11 Proof tests: 100 concurrent claimers x 20 rounds, redelivery, sweeper recovery, poison message.
- README, architecture and results updated.

### Phase 2 gate (2026-12-13, Windows 11, Docker Desktop): passed

```text
docker compose up -d --build --wait    (over the Phase 1 database)
  db, redis, elasticmq, api, worker, sweeper   healthy
  migrate                                      exited 0
alembic current                        0002 (head)
GET /readyz                            database ok, redis ok, queue ok
live flow                              form report -> approve -> claim -> en_route -> on_site
                                       -> resolved; second claim 409; signed SMS accepted
docker compose stop worker sweeper     both exit 0
ruff check / format / mypy             clean
pytest (fresh clone)                   433 passed, 95% line and branch coverage
100 concurrent claims x 20 rounds      exactly one winner every round (docs/results.md)
pre-commit run --all-files             passed
```

### Fixes after the gate (2026-12-14)

- Hidden NUL or half-emoji characters no longer cause server errors, and reports containing them are kept.
- SMS and WhatsApp reports are located by the place they name; approval needs a location (ADR-011).
- Login attempts are limited (ADR-012).
- 456 tests passed, 95% line and branch coverage; checked live on a new stack.

## Phase 3: design system, coordinator dashboard, live updates

- 3.1 Vite, React and strict TypeScript with Tailwind, ESLint, Prettier and Vitest; a `frontend` compose service.
- 3.2 Two themes with a contrast test, and the shared components needed so far (ADR-013).
- Backend for the dashboard: /camps, /volunteers/active, /stats/overview, /public/config and /public/places.
- 3.4 WebSocket feed at `/api/v1/ws` with per-connection filtering, heartbeat and a stats tick every 5 s (ADR-014). Proven over a real socket: a coordinator hears a processed report, bad tokens close with 4401, volunteers get only nearby and own requests without phone numbers.
- 3.3 Typed API client from the exported OpenAPI file, in-memory access token with a cookie refresh shared across tabs, role-guarded routes, and a sign-in page with demo buttons.
- 3.5 Live client with backoff and jitter, a 45 s silence watchdog, and a refetch on every reconnect.
- 3.6 to 3.10 Coordinator dashboard at `/coord`: clustered map with urgency icons, pulsing critical markers, heat map, camp occupancy rings, volunteers; virtualised requests list with URL filters; review queue; camps and statistics; KPI strip; activity ticker; detail drawer with assignment, editing and a version-conflict dialog; command palette and shortcuts (`M` waits for Phase 4, ADR-015).
- 3.11 to 3.13 Report form with map pin, place suggestions and a QR tracking code; status page that polls every 10 s; sign-in.

### Phase 3 gate (2026-12-15)

```
docker compose up -d --build --wait   all services healthy, including frontend (fresh stack, seeded)
playwright happy path                 report -> review queue -> approve -> open on the map     passed
playwright live update                new report visible on the dashboard in 169-405 ms        passed (limit 2000 ms)
playwright phone report               form works on a Pixel 7 screen, no sideways scroll        passed
vitest                                75 passed
eslint / tsc / prettier               clean
pytest                                480 passed
ruff / format / mypy                  clean
manual check                          both themes, see docs/media/coord-dashboard.png and coord-dashboard-light.png
```

Found and fixed while checking: form fields lost their `ref` under React 18 (fields now use `forwardRef`);
marker icons were requested before the map listener existed (now supplied on load).
Known gaps: the Requests tab filters the board in the browser, so closed history beyond the newest 200
is not browsable yet; the `M` merge shortcut waits for duplicate detection.

### Phase 3 verification pass (2026-12-15)

Checked by hand in a browser on a freshly built, seeded stack: sign-in, every dashboard tab, the
detail drawer, the command palette, both themes, and the report form through to the tracking page on a
phone-sized screen. Found and fixed:

- The command palette matched letters scattered through long descriptions, so "velach" found requests
  from other areas. It now needs each typed word to appear (tested).
- Camps showed raw inventory keys such as `water_litres`; now plain words (tested).
- The status donut gave a fixed-size chart warning; it now sits in a sized box.
- A client that left before the first read was logged as a server warning with a traceback; it is now
  treated as the ordinary disconnect it is.

Added GitHub Actions (`.github/workflows/ci.yml`): backend lint, types and tests; frontend lint, tests and
build; the browser tests against the full stack; and a gitleaks scan of the whole history (clean).
The dashboard is built for a desktop screen; on a phone it stacks but the layer legend covers much of the map.
