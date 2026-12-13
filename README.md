# ReliefGrid

A flood-response coordination platform for Chennai.

In the 2015 floods and Cyclone Michaung (2023), requests for help were scattered across chat
groups, social media and phone calls. The same family was reported many times while other streets
got no help. ReliefGrid aims to take every request into one durable intake, turn messy Tamil,
English and mixed text into structured tasks, and give coordinators, volunteers and relief camps
one live picture.

> **Status: Phase 1 of 9 (foundations) is complete.** There is no user interface yet. The plan is
> in [PLAN.md](PLAN.md) and the running log in [docs/progress.md](docs/progress.md).

## What works today

- Postgres 16 with PostGIS and pgvector, Redis, and an SQS-compatible queue with a dead-letter queue
- A FastAPI service with JSON logs, a trace id on every request, problem+json errors, health checks
  and Prometheus metrics
- The full database schema, as one reversible migration
- Accounts and roles: refresh-token rotation with reuse detection, and a test that checks every
  route against every role
- A Chennai gazetteer of 101 places with Tamil spellings
- Demo data: 25 volunteers, 20 relief camps and 40 help requests (all invented)

## Run it locally

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/). No cloud account or API
key is needed.

```powershell
git clone https://github.com/neharam27/reliefgrid.git
```

```powershell
cd reliefgrid
```

```powershell
Copy-Item .env.example .env
```

```powershell
docker compose up -d --build --wait
```

```powershell
docker compose run --rm api python -m scripts.seed
```

Then open the API documentation at <http://127.0.0.1:8010/docs>. To stop everything, run
`docker compose down` (add `-v` to delete the database too).

| Service  | Address                 |
|----------|-------------------------|
| API      | <http://127.0.0.1:8010> |
| Postgres | `127.0.0.1:5433`        |
| Redis    | `127.0.0.1:6380`        |
| Queue    | `127.0.0.1:9324`        |

Change a port in `.env` if it is taken.

### Demo accounts

These exist only when `DEMO_MODE=true`, and every one uses the password in `DEMO_PASSWORD`
(`demo-password` by default). Never enable demo mode on a real deployment.

| Login        | Role                 |
|--------------|----------------------|
| `admin@demo` | Admin                |
| `coord@demo` | Coordinator          |
| `camp@demo`  | Camp manager         |
| `boat@demo`  | Volunteer with a boat |
| `van@demo`   | Volunteer with a van |
| `walk@demo`  | Volunteer on foot    |

## Development

Backend work needs [uv](https://docs.astral.sh/uv/) as well as Docker. The tests start their own
throwaway containers.

| Task                 | PowerShell                       | make                |
|----------------------|----------------------------------|---------------------|
| Start the stack      | `.\scripts\dev.ps1 up`           | `make up`           |
| Seed demo data       | `.\scripts\dev.ps1 seed`         | `make seed`         |
| Apply migrations     | `.\scripts\dev.ps1 migrate`      | `make migrate`      |
| Run backend tests    | `.\scripts\dev.ps1 test-backend` | `make test-backend` |
| Lint and type-check  | `.\scripts\dev.ps1 lint`         | `make lint`         |
| Format               | `.\scripts\dev.ps1 fmt`          | `make fmt`          |

The same without either wrapper:

```powershell
docker compose up -d --build --wait
```

```powershell
uv run --directory backend pytest
```

Install the commit hooks (lint, types, secret scan) once:

```powershell
uv run --directory backend pre-commit install
```

## Documentation

- [Architecture](docs/architecture.md)
- [Decisions](docs/decisions.md): where the build differs from the plan, and why
- [Original spec](docs/spec.md)

## Licence

[MIT](LICENSE). Place coordinates are partly from OpenStreetMap, © OpenStreetMap contributors (ODbL).
