# ReliefGrid

A flood-response coordination platform for Chennai.

In the 2015 floods and Cyclone Michaung (2023), requests for help were scattered across chat
groups, social media and phone calls. The same family was reported many times while other streets
got no help. ReliefGrid aims to take every request into one durable intake, turn messy Tamil,
English and mixed text into structured tasks, and give coordinators, volunteers and relief camps
one live picture.

> **Status: Phase 8 of 9 (cloud deployment) is done.** The Terraform stack was applied once to a real
> AWS account, the app was deployed to it and a report went through the whole pipeline
> (CloudFront, API, queue, worker). The dev stack costs about 0.15 USD an hour, so it is destroyed
> after use (see the runbook). Load tests and
> final polish come next. The plan is in
> [PLAN.md](PLAN.md), the running log in [docs/progress.md](docs/progress.md) and the cloud
> manual in [docs/runbook.md](docs/runbook.md).

![A simulated flood night, replayed over three minutes on the coordinator map](docs/media/hero.gif)

*A made-up night of about 600 reports across Chennai, replayed in three minutes through the real
pipeline. Everything in it is invented.*

![A volunteer updating a task with no signal, then syncing](docs/media/volunteer-offline.gif)

## What works today

- **Flood replay**: one click replays a simulated Cyclone-Michaung-style night through the real
  intake, worker, duplicate detector, claim logic and live feed, with a timeline of the request
  rate under the map and 25 volunteers moving to tasks ([how](docs/decisions.md))
- **Monitoring**: Prometheus and Grafana come up with the stack, with a ReliefGrid dashboard of
  intake rate, latency, queue depth, dead letters, claims and live connections
  ([screenshot](docs/media/grafana.png)). One trace id follows a message from intake to the live
  event, and a test proves it
- Camp managers keep their camp's count and stock on a phone at `/camp`; coordinators see it change
  live and are warned when a camp fills or runs low. A public page at `/status` shows the counts by
  area with no personal detail, and an admin screen at `/admin` manages users and the audit log
- Every screen is in English and Tamil, with a toggle ([notes](docs/i18n.md))
- A volunteer app at `/volunteer` that keeps working with no signal: nearby tasks on a map, a
  slide to update the status, notes and photos, and the nearest camp with space. Changes are kept on
  the phone and sent once when the connection returns ([measured](docs/results.md)); if the task was
  reassigned meanwhile, the volunteer is told instead of overwriting it. It can be installed, and can
  download the map around the volunteer beforehand
- Messages are read by an AI pipeline: Tamil, Tanglish or English text becomes a structured request
  (needs, people, who is vulnerable, water depth, place) and is placed on the map. The model never
  decides urgency: ten fixed rules do, and each request shows which rule fired
  ([how it was measured](docs/ai-eval.md))
- Several reports of one incident are grouped into a cluster, drawn linked on the map and merged by
  a coordinator in one click, with an *explain* panel that shows what the AI based each field on
  ([screenshot](docs/media/ai-explain.png))
- A demo SMS simulator that shows a message passing through the pipeline step by step

- A coordinator dashboard at `/coord` ([screenshot](docs/media/coord-dashboard.png)): a live map of requests (clustered, colour and icon by urgency,
  critical ones pulsing), a heat map of open need, relief camps with occupancy rings, volunteers,
  a review queue with keyboard shortcuts, statistics, a live activity feed and a command palette.
  Dark "control room" and light themes
- Live updates over a WebSocket: a report appears on a coordinator's screen well under two seconds
  after it is sent ([measured](docs/results.md))
- A public report form for phones (`/report`) with a map pin, and a status page (`/track/:id`)
- Reports from a web form and from signed SMS and WhatsApp webhooks, stored before anything else,
  with a tracking code and a public status page that shows no personal data
- A background worker and a sweeper, so a redelivered or lost queue message neither doubles nor
  loses a report
- Coordinators review, approve, correct and assign; volunteers find nearby tasks and report progress.
  A request needs a map location before it can be approved
- Limits on report and login attempts
- Claiming a task is atomic: in [100 simultaneous claims](docs/results.md), exactly one wins
- An audit trail for every change, and reporters' phone numbers shown only to whoever is helping
- Postgres 16 with PostGIS and pgvector, Redis, and an SQS-compatible queue with a dead-letter queue
- A FastAPI service with JSON logs, a trace id on every request, problem+json errors, health checks
  and Prometheus metrics
- The full database schema, as one reversible migration
- Accounts and roles: refresh-token rotation with reuse detection, and a test that checks every
  route against every role
- A Chennai gazetteer of 101 places with Tamil spellings, matched exactly or by close spelling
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

Then open the app at <http://127.0.0.1:5173>, choose **Sign in** and pick the coordinator demo
account. The API documentation is at <http://127.0.0.1:8010/docs>. To stop everything, run
`docker compose down` (add `-v` to delete the database too).

| Service  | Address                 |
|----------|-------------------------|
| App      | <http://127.0.0.1:5173> |
| API      | <http://127.0.0.1:8010> |
| Postgres | `127.0.0.1:5433`        |
| Redis    | `127.0.0.1:6380`        |
| Queue    | `127.0.0.1:9324`        |

Change a port in `.env` if it is taken.

### Try the whole flow

Run these in one PowerShell window, after seeding. They report a need, approve it as the
coordinator and claim it as a volunteer.

```powershell
$api = 'http://127.0.0.1:8010/api/v1'
$report = Invoke-RestMethod "$api/intake/form" -Method Post -ContentType 'application/json' -Body (@{ phone = '+91 90000 00042'; description = 'Water at chest level, two elderly people upstairs'; location_text = '3rd Street, Velachery' } | ConvertTo-Json)
```

```powershell
function Get-DemoHeaders($login) { @{ Authorization = 'Bearer ' + (Invoke-RestMethod "$api/auth/login" -Method Post -ContentType 'application/json' -Body (@{ login = $login; password = 'demo-password' } | ConvertTo-Json)).access_token } }
$coordinator = Get-DemoHeaders 'coord@demo'
$volunteer = Get-DemoHeaders 'boat@demo'
```

```powershell
$request = (Invoke-RestMethod "$api/review-queue?limit=200" -Headers $coordinator) | Where-Object description -like 'Water at chest level, two elderly*' | Select-Object -Last 1
Invoke-RestMethod "$api/requests/$($request.id)/approve" -Method Post -Headers $coordinator | Select-Object status, area, urgency
```

```powershell
Invoke-RestMethod "$api/requests/$($request.id)/claim" -Method Post -Headers $volunteer | Select-Object status, contact_phone
Invoke-RestMethod "$api/intake/$($report.tracking_id)/status"
```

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

### Watch the flood replay

Open <http://localhost:5173>, press **Watch the flood replay**, or sign in as a coordinator and
press Ctrl+K, then "flood replay". It takes about three minutes and replaces any earlier replay's
data. Or from a terminal, with the stack running:

```powershell
.\scripts\dev.ps1 replay
```

Open <http://localhost:3001> to watch Grafana while it runs; it needs no sign-in and listens on this
machine only. `--speed`, `--count` and `--seed` change the night, for example
`docker compose exec api python -m scripts.simulate_flood --speed 600 --count 100`.

### Try offline mode

The address above runs the development server, which has no service worker. With the stack running,
Node and pnpm installed (see below), build and serve the installable app:

```powershell
.\scripts\dev.ps1 pwa
```

Open <http://localhost:4173>, sign in as **Volunteer with a boat** and claim a task. Then switch off
the network in the browser's developer tools (Network, then "Offline"), update the task, reload, and
switch it on again. A real phone needs the app on HTTPS, which comes with the cloud deployment.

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
| Frontend unit tests  | `.\scripts\dev.ps1 test-frontend` | `make test-frontend` |
| Browser tests        | `.\scripts\dev.ps1 e2e`          | `make e2e`          |
| Replay a flood night | `.\scripts\dev.ps1 replay`       | `make replay`       |

The same without either wrapper:

```powershell
docker compose up -d --build --wait
```

```powershell
uv run --directory backend pytest
```

The frontend needs [Node 20](https://nodejs.org/) and pnpm (`npm install -g pnpm@9`). Install once
with `pnpm install` in `frontend/`. On Windows, keep the checkout in a short path such as
`C:\src\reliefgrid`: pnpm's folder names are long and a deep path goes over the 260-character limit. For fast edits, run the Vite server on your machine against
the stack in Docker (first run `docker compose stop frontend`; the app is then at
<http://localhost:5173>):

```powershell
cd frontend
```

```powershell
pnpm install
```

```powershell
pnpm dev
```

The browser tests drive a running, seeded stack. The offline ones build the app first. They use a blank map style, so they never ask a
public tile server for anything, and they use Edge on Windows (set `PW_CHANNEL` to use another):

```powershell
pnpm e2e
```

Install the commit hooks (lint, types, secret scan) once:

```powershell
uv run --directory backend pre-commit install
```

## Documentation

- [Architecture](docs/architecture.md)
- [Decisions](docs/decisions.md): where the build differs from the plan, and why
- [Measured results](docs/results.md)
- [Original spec](docs/spec.md)

## Licence

[MIT](LICENSE). Place coordinates are partly from OpenStreetMap, © OpenStreetMap contributors (ODbL).

## The AI settings

The default needs no key and no network: `LLM_PROVIDER=fake` reads messages with keyword rules,
`EMBEDDER=fake` hashes text, and `GEOCODER=gazetteer` uses the bundled place list. To use real ones,
set these in `.env` (see `.env.example`):

| Setting | Values | Notes |
|---|---|---|
| `LLM_PROVIDER` | `fake`, `anthropic`, `openai` | the last two need `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` |
| `EMBEDDER` | `fake`, `fastembed`, `openai` | `fastembed` works only when the backend runs outside Docker: `uv sync --extra embeddings` (downloads a model). The Docker image does not include it yet |
| `GEOCODER` | `gazetteer`, `nominatim` | `nominatim` adds OpenStreetMap search, 1 request a second, cached |

Score the pipeline on the 330 labelled messages with
`uv run python -m ai.eval.run_eval --provider fake` (in `backend/`). A paid provider asks for
`--confirm-paid`, because it makes one call per message.
