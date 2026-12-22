# Architecture

```mermaid
flowchart LR
  subgraph Intake
    F[Web form /report] --> API
    W[Simulated WhatsApp] --> API
    S[Simulated SMS] --> API
  end
  API[FastAPI<br/>202 Accepted] -->|1. durable write| PG[(Postgres 16<br/>PostGIS + pgvector)]
  API -->|2. enqueue id + trace_id| Q[[SQS / ElasticMQ]]
  Q -->|after 5 failures| DLQ[[DLQ]]
  SW[Sweeper] -->|re-enqueue stuck| Q
  SW --- PG
  Q --> WK[AI workers<br/>autoscale on backlog]
  WK --> LLM[LLMProvider<br/>Anthropic / OpenAI / Fake]
  WK --> EMB[Embedder<br/>fastembed / OpenAI / Fake]
  WK --> GEO[Geocoder<br/>Gazetteer then Nominatim]
  WK -->|request + cluster + urgency + audit| PG
  WK -->|event| R[(Redis pub/sub)]
  API -->|events| R
  R --> WS[WebSocket fan-out]
  WS --> C[Coordinator<br/>Command Center]
  WS --> V[Volunteer PWA<br/>offline outbox]
  V <-->|REST /sync| API
  CM[Camp manager] --> API
  P[Public status] --> API
```

The diagram shows the whole system. Locally it runs under Docker Compose; in AWS the same images run
on ECS (applied once to a dev account, then destroyed). `docs/progress.md` says what was checked.

## What runs today (Phase 9)

- **Intake** writes the raw message to Postgres in one transaction, then enqueues its id. If the
  queue is down the report is still accepted, and after three failed attempts in a row intake stops trying for 10 s (a circuit breaker, ADR-031) so that it is not slowed down; the sweeper enqueues what was skipped.
- **Worker** claims the message with a conditional update, creates the request, and commits both
  together. A redelivered message changes nothing.
- **AI pipeline** (`ai/pipeline.py`, called by the worker): extract with the chosen provider, find
  the place (pin, then gazetteer, then optionally Nominatim), embed a short summary, and score
  urgency with fixed rules. The worker then looks for a duplicate (pgvector similarity, within
  500 m and 6 h), routes the request (open, or `needs_review` with reasons) and writes it with its
  evidence. Nothing in the pipeline can raise urgency by being told to.
- **Sweeper** re-enqueues old pending messages and frees ones whose worker died.
- **Request API** changes status only through a checked, conditional update with an audit entry, so
  two people acting at once cannot both win.
- **Events** are published to Redis after each commit. Each API process subscribes once and copies
  every event to the connections it holds, after removing what each person may not see (ADR-014).
- **WebSocket** (`/api/v1/ws`): coordinators receive everything; volunteers receive requests within
  10 km and their own. A connection ends when its token does. A `stats.tick` every 5 s carries the
  counters.
- **Dashboard** (`/coord`): the browser holds the list of requests in a query cache and applies each
  event to it by id and version, so the map and lists change without reloading. After any
  reconnect, and every 60 s, it refetches, because the feed is at-most-once.
- **Public pages** (`/`, `/report`, `/track/:id`, `/status`) use the same API, with no sign-in.
  `/status` reads `GET /public/status`, which has counts only (ADR-022).
- **Camps**: a camp manager changes their camp by amounts that the server applies to a locked row
  (ADR-021), and every change is published as `camp.updated` to coordinators and volunteers.
- **Admin** (`/admin`): users, organisations, failed messages and the audit log, admin only.
- **Languages**: English and Tamil are bundled with the page; the API speaks English (ADR-020).
- **Flood replay** (`/api/v1/demo/replay/*`, demo mode only): a seeded night of about 600 reports
  is sent through the real intake endpoints at a chosen speed while 25 volunteers claim, travel to
  and resolve tasks, camps fill and the coordinator approves what needs review (ADR-024). Progress
  is published as `replay.progress`, and the dashboard draws it as a timeline under the ticker;
  volunteers' positions arrive as `volunteer.moved`.
- **Monitoring** (compose): Prometheus scrapes the API, worker, sweeper and a small queue exporter
  (ADR-025) every two seconds; Grafana opens on a provisioned ReliefGrid dashboard. One `trace_id`
  is carried from intake to the queue's message attribute, the worker's log lines, the audit entry
  and the WebSocket event, and a test follows it (`test_one_trace_id_follows_a_message_all_the_way`).
- **Volunteer app** (`/volunteer`): reads and writes its own database on the phone (IndexedDB); an
  outbox sends changes to `/sync/updates` and then fetches `/sync/tasks`. A service worker keeps the
  app and the map available offline (ADR-018, ADR-019). Photos go through
  `/uploads` to a local folder, or to an S3 bucket in the cloud (ADR-029).

```mermaid
sequenceDiagram
  participant V as Volunteer
  participant P as Phone database
  participant A as API
  V->>P: slide to "On site" (no signal)
  P-->>V: shown at once, marked waiting
  Note over P,A: connection returns
  P->>A: PUT photo, then POST /sync/updates (ids made on the phone)
  A->>A: insert by id (a repeat is a duplicate), check the task as it is now
  A-->>P: applied, or rejected with the current task
  P->>A: GET /sync/tasks?since=
  A-->>P: what changed, and what to drop
```

```mermaid
sequenceDiagram
  participant W as Worker
  participant R as Redis
  participant A as API process
  participant B as Coordinator browser
  W->>R: publish request.created (after commit)
  R->>A: event
  A->>A: for each connection: filter, strip phone numbers, queue
  A->>B: WebSocket message
  B->>B: patch the cache by id, update map and ticker
```

## In AWS (applied once to a dev account)

```mermaid
flowchart LR
  user([Browser or phone]) --> cf[CloudFront]
  cf -- "/ (app files)" --> s3[(S3: built app)]
  cf -- "/api, /readyz\nsecret header" --> alb[Load balancer]
  alb --> api[ECS: API]
  api --> rds[(RDS Postgres + PostGIS)]
  api --> redis[(ElastiCache Redis)]
  api --> sqs{{SQS + dead-letter}}
  api --> photos[(S3: photos)]
  sqs --> worker[ECS: worker, autoscaled on backlog]
  worker --> rds
  worker --> redis
  eb((EventBridge, every minute)) --> sweeper[ECS: sweeper --once]
  sweeper --> rds
  sweeper --> sqs
  gh[GitHub Actions] -. "OIDC, no keys" .-> ecr[ECR] -.-> api
```

Everything runs in private subnets without a route to the internet. AWS services are reached through
VPC endpoints (or a NAT, with `use_nat`). Only CloudFront is public. The reasons for each choice, and
what is deliberately left out, are in ADR-028; how to run it is `docs/runbook.md`.

## Life of a request

```mermaid
stateDiagram-v2
  [*] --> needs_review
  needs_review --> open: approve (needs a location)
  needs_review --> rejected: reject
  needs_review --> merged
  open --> claimed: claim or assign
  open --> rejected
  open --> merged
  claimed --> en_route
  en_route --> on_site
  on_site --> resolved
  claimed --> open: unclaim
  en_route --> open: unclaim
  claimed --> unreachable
  en_route --> unreachable
  on_site --> unreachable
  unreachable --> open: coordinator reopens
  resolved --> [*]
  rejected --> [*]
  merged --> [*]
```
