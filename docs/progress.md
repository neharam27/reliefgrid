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
is not browsable yet; the `M` merge shortcut waits for duplicate detection (built in Phase 4).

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

## Phase 4: AI pipeline

- 4.1 to 4.3 `Extraction` schema (with a committed JSON-schema snapshot), a fake provider that reads English, Tanglish and Tamil script, Anthropic (forced tool call) and OpenAI (JSON schema) providers with timeouts, retries and one validation retry, tested with recorded response shapes. The prompt treats the message as untrusted data; nine few-shots are checked against the schema.
- 4.4 Embedders: fake, FastEmbed (optional extra, loaded once) and OpenAI. 4.5 Geocoders: gazetteer (exact then close spelling), Nominatim (bounded to Chennai, 1 request a second, cached) and a chain.
- 4.6 Urgency rules R1 to R10 with a test for each rule and for the order they apply in. 4.7 Duplicate search, routing and the pipeline wired into the worker (ADR-016). 4.8 Integration tests: messy messages, three paraphrases in one cluster, an injection that does not raise urgency, spam sent to review.
- 4.9 Merge: cluster view with a 500 m map, similarity and time gap per report, merge selected or all, not-a-duplicate, `M` shortcut; backend audits both sides (ADR-017). Duplicates are drawn linked on the command map.
- 4.10 Explain panel: the message with the AI's quotes highlighted, confidence bars, urgency and review reason chips, and a "fix location" pin.
- 4.11 Evaluation: 330 labelled messages, `run_eval`, `report`, charts, and a CI check against `baseline_fake.json` ([ai-eval.md](ai-eval.md)).
- 4.12 SMS simulator in demo mode, driven by `pipeline.step` events.

The fake provider and fake embedder score as follows on the evaluation set (see
[ai-eval.md](ai-eval.md) for what that does and does not show): needs F1 0.90, location 0.99,
spam F1 1.00, urgency 0.85, critical recall 0.75, duplicate pair F1 0.61.
No paid provider and no downloaded embedding model has been run: that waits for the owner's agreement.

### Phase 4 gate (2026-12-16)

```
docker compose up -d --build --wait   all services healthy on a fresh, seeded stack
playwright (desktop + mobile)         5 passed: three paraphrases form one cluster, linked on the map
                                      and merged; SMS simulator lights all six steps; report -> approve
                                      -> open; live update in 429 ms (limit 2000 ms); phone report
vitest                                110 passed
eslint / tsc / prettier / build       clean
pytest                                616 passed
ruff / format / mypy                  clean
ai eval (fake, 330 messages)          written to docs/ai-eval.md; CI check on 50 messages passes
screenshot                            docs/media/ai-explain.png
```

Found and fixed while checking:

- **Duplicates arriving together were not grouped.** Two workers handling two reports of one incident
  at the same moment each looked for a match before the other had committed, so neither found it. A
  database lock now serialises the match-and-insert step (the slow model call is outside it), and a test
  that processes three paraphrases at once fails without it.
- Browser tests found their report by the words typed into it, which the AI now rewrites into a
  summary. They find it by id instead.
- The fake provider missed most chain messages in Tanglish and Tamil; it now recognises the common
  ones (this is the "tuned on its own test set" caveat in [ai-eval.md](ai-eval.md)).
- A merge cannot be undone: it follows the same rule as every finished status (ADR-017).

Not done: no paid provider (Anthropic, OpenAI) and no downloaded embedding model (fastembed) has been
scored, so there is no measured number for either. Running them needs the owner's agreement. The
fake embedder separates close incidents poorly (duplicate precision 0.46 at the 0.85 cut-off), which a
real embedding should improve. *(Later measured, ADR-034: it did not. The real model's precision at
0.85 is 0.48.)*

### Phase 4 re-check (2026-12-17)

A second look, with a fresh clone and awkward messages, found problems the gate had not. Fixed:

- The keyword reader read "we are safe now, no rescue needed" as a high-priority rescue and published
  it to volunteers. It now drops needs the sender rules out and holds such messages for a person.
  It also missed being caught upstairs in Tanglish, chest-deep water in Tamil and Tanglish, and it
  counted "one of us" as a head count.
- The demo requests had no evidence or embeddings, so the explain panel was nearly empty and a new
  report about one was never flagged as a duplicate.
- A pin in another country was accepted with full confidence.
- The evaluation report said samples had been read "by hand"; they had been read by the AI assistant.
  The wording is corrected, 60 labels were checked and one ambiguous phrase reworded. Speed and cost
  were added to the report.
- The stats bar scrolled on a 1440-pixel screen, and `make replay` pointed at a missing script.

Scores on the evaluation set moved from needs F1 0.90 to 0.91, urgency 0.85 to 0.89, critical recall
0.75 to 0.85 and duplicate pair F1 0.61 to 0.64. The fixes were written against examples like the ones
that failed, so these remain a regression guard, not a claim of quality.

Checked afterwards: 647 backend tests and 110 frontend tests pass, lint and types are clean, the five
browser tests pass on a freshly seeded stack, and the awkward messages were sent again.

Still open: `fastembed` is not in the Docker image (PLAN 4.4), no paid provider has been run, and no
person has reviewed the evaluation labels.

## Phase 5: volunteer app that works offline (2026-12-17)

Built: the volunteer screens (nearby map with a list, task detail with slide-to-advance, note and
photo, nearest camp with space, my tasks), an outbox that keeps every change until the server has
it, an installable app with a service worker and a downloadable map area, `/sync/tasks`,
`/sync/updates`, photo upload and the volunteer's own location and availability. Coordinators now
see the notes and photos sent from the field. See ADR-018 and ADR-019.

Found by checking after the tests passed, and fixed:

- A note written offline was refused, and seen only as "not applied", if a coordinator had changed
  the status meanwhile.
- A photo could be replaced after it had been sent, by uploading again under the same id.
- The three demo volunteers were seeded as off duty, because each already holds a task.
- The map's credit line lay on top of the task list.
- A newly signed-in volunteer could briefly see the previous one's refusal banners.
- An approved request still said it was "waiting for a person".

Checked on a stack rebuilt from nothing: the backend tests, 137 frontend tests, lint and types,
and all eight browser tests. Also tried once by hand-written throwaway scripts: an expired login
with work waiting, opening the app from nothing with no signal, a drag that stops short, a photo of
random noise (shrunk to 290 KB and shown to the coordinator), Background Sync with no page open,
and the real street map downloaded and then used offline.

Not done: tried only in Edge imitating a Pixel 7, never on a real phone or in Safari or Firefox;
Background Sync was triggered by the test tool, not by a returning signal; the Lighthouse
performance and accessibility targets for `/volunteer` have not been measured; the Docker frontend
is still the development server, so offline mode needs `dev.ps1 pwa`.

## Phase 6: camps, public status, languages, admin and polish (2026-12-19)

Built:

- **Camps.** Camp managers change their own camp (`PATCH /camps/{id}`: people in, a change in
  people, beds, open or closed), keep its stock (`PUT /camps/{id}/inventory`) and see it on `/camp`,
  a phone screen with a large stepper that repeats while held. `GET /camps/nearest`, `camp.updated`
  events and low-stock detection. Coordinators get a camps tab with "full", "low stock" and "has
  space" filters, and a toast when a camp passes 85%, fills up, goes over its beds, runs low on an
  item or closes. See ADR-021.
- **Public status** (`/status`, `GET /public/status`): totals, requests by area as circles at
  neighbourhood centres, and each camp as space available, nearly full or full. A test walks the
  JSON for any phone, name, description, coordinates finer than an area or id. See ADR-022.
- **Languages.** Every screen is in English and Tamil, with a toggle, a Tamil font and `Intl` dates
  and numbers. See ADR-020 and [docs/i18n.md](i18n.md).
- **Admin** (`/admin`): create, change and switch off users (role, organisation, camp, password
  reset), organisations, failed messages with retry, and a searchable audit log.
- **Landing page** (`/`) with live counters from the public status, the pipeline as an animation and
  one-click demo sign-ins; a **skip link**, focus rings, polite live regions for the ticker and the
  offline banner.

Found by checking after the tests passed, and fixed:

- The accessibility checks found real problems on first run: the tracking page's upcoming steps
  were too faint (contrast 3.5:1), every map marker was a focusable "Map marker" button wrapped
  around the real button, the command palette button's name did not start with its visible text,
  the key figures strip scrolled with no way to reach it by keyboard, and the status donut was an
  unnamed image that could take focus.
- The offline banner is now a polite status, not an alert, which the offline test had to follow.
- The public status map did not show the northern and southern areas on a narrow screen; it now
  frames all of them.
- The coordinator's tabs were wider than their panel in Tamil.
- The service worker's type check pulled in the page's language code through a type import.
- A stale ORM read returned the old stock after an update.

Checked: 708 backend tests, 161 frontend unit tests, lint and types, and 22 browser tests on a
stack built from nothing (19 desktop and mobile, 3 offline), including the gate: a camp manager's
count appearing on a coordinator's screen, and axe on every main screen with no serious or
critical violation. Also looked at by eye in Tamil: landing, status, camp manager, coordinator
camps tab and the volunteer screen, at desktop and phone width.

Not done:

- The Tamil was written by the AI assistant. No Tamil speaker has read it.
- Accessibility is machine-checked only: no keyboard-only or screen-reader walkthrough, axe ran in
  English except the landing page, and the light theme of the control room was not checked.
- Rarer server error sentences stay English in Tamil mode.
- Tried only in Edge (imitating a Pixel 7 for the phone views); not on a real phone, Safari or
  Firefox. Lighthouse scores have not been measured.
- The public map shows circles, not area shapes, because the project has no area polygons.

### Phase 6, checked again (2026-12-21)

A second check on a fresh stack, with hostile input and by keyboard, found problems that the tests
above had passed. Task 6.5 had been ticked while some text was still English. All are fixed, each
with a test:

- One arrow key on the admin role list saved a new role, making a volunteer an administrator.
  Changes now wait for Save and a confirmation (ADR-023).
- A camp could not list an item named in Tamil, or with a hyphen or brackets; the refused row then
  blocked every other stock save, and no item could ever be removed. Any script is accepted and
  items can be removed (`DELETE /camps/{id}/inventory`).
- A new manager silently took a camp from its old one. Now refused unless asked for.
- English was left in the theme button, the page-load error, the volunteer markers' "task(s)", the
  urgency reasons and the refusals on a volunteer's phone. The lint rule had only looked at text,
  not attributes.
- Blank and duplicate names were accepted.
- Closing a dialog dropped keyboard focus to the top of the page.
- The admin user list widened the whole page on a phone, and the control room header hid figures
  off to the side below about 1680 pixels.
- Offline, the camp screen still took presses it could not save, and showed two banners.
- One offline browser test could fail by timing, because two elements matched its banner.

Checked: 716 backend tests, 165 frontend unit tests, lint and types, 22 desktop and mobile browser
tests and 3 offline ones. The offline tests claim real tasks, so running them again and again on
one database uses up the open ones; they pass on freshly seeded data, as CI gives them.

## Phase 7: flood replay and monitoring (2026-12-22)

Done: 7.1 to 7.5 (tasks ticked in PLAN.md). Decisions are ADR-024 to ADR-026.

- **Simulator** (`backend/scripts/simulate_flood.py`, `app/demo/replay/`): a seeded night of 600
  reports over six simulated hours, in English, Tanglish and Tamil, from 23 areas with the nine
  worst-hit ones weighted three times, with 15 % repeats (from another phone, in other words), 1.5 %
  spam, and a rate that peaks near 3 a.m. It sends through the real form and signed webhook
  endpoints and moves 25 volunteers and the coordinator through the real API. `--speed`, `--count`
  and `--seed` work as specified.
- **Demo API and UI**: `/demo/replay/start|stop|status` exist only with `DEMO_MODE=true`, for
  coordinators and admins, one night at a time. The dashboard has a timeline under the ticker
  (request-rate curve, progress head, a read-out you can move with the arrow keys) and a start
  action in the command palette and on the landing page. Volunteers glide on the map as they move.
- **Monitoring**: Prometheus and Grafana in compose (digest-pinned, bound to this machine,
  Grafana read-only with telemetry off), a queue exporter, and a provisioned dashboard
  ([screenshot](media/grafana.png)). I ran every panel's query against Prometheus: all return
  data during a replay.
- **Trace id**: one test follows a report from the intake response header, through the queue
  message's attribute, the API's and worker's log lines and the audit entry, to the WebSocket event.
- **Hero animation**: `docs/media/hero.gif`, recorded by `record-demo.spec.ts` from a real
  replay. It is built from screenshots, not video (ADR-026).

### Problems found and fixed while building it

- Starting a second night while the worker was still on the first made the clean-up fail on a
  foreign key. The clean-up now takes the worker's lock and locks the old messages first; a test
  reproduces the race.
- Reports said to be from one neighbourhood were pinned inside another, so the dashboard named the
  wrong place. Pins are now drawn so the nearest gazetteer place is the one named.
- The replay's intake would have been refused by the per-address limit. A correctly signed form
  request now skips that one limit, in demo mode only (ADR-024).
- The replay kept using access tokens after the computer had slept, because their age was measured
  by a clock that stops during sleep. Found when a recording was interrupted by one; now measured
  by the wall clock, with a test.
- The frontend image took 18 minutes to build because it changed ownership of every file in
  `node_modules`. It now changes only what Vite writes to.
- Ticker rows overlapped while animating, the hourly figure stayed at 0 for the whole night, and
  the timeline covered the map credit.
- Recording against the development server gave 8 to 15 frames a second and screenshots that took
  15 seconds; the recording now uses a production build.

### Checked

729 backend tests, plus 43 replay, WebSocket and token tests rerun after the last change; 174
frontend unit tests; lint and types; on a freshly created stack, 22 desktop and mobile browser tests,
2 replay tests and 3 offline tests. A full replay on a fresh stack sent 600 of 600 reports with
none refused.

### Known limits

- The two limits found here are fixed below (Phase 7, before Phase 8).
- **The recording takes about five minutes**, not three, because each screenshot takes time on top
  of the replay. The film plays for about ten seconds.

## Before Phase 8: duplicates, extractor gaps, replay commands (2026-12-22)

- **Area-only duplicates** (ADR-027): a report that names only a neighbourhood must now be at
  least 0.90 alike (was 0.85) to be flagged against another. Map pins and one caller's own repeats
  keep 0.85. Measured over three replay nights, wrongly flagged area-only reports fell from 21 to 26 %
  to 4 to 9 %, and true repeats caught from 90 to 94 % to 70 to 82 %. Tests cover each case: two
  neighbourhoods apart, word for word, same caller, two pins, and a pin against a neighbourhood.
- **Extractor**: "nothing to eat", "not eaten", "starving" and the Tamil word for ambulance are
  now read as food and medical. The evaluation was rerun: needs F1 0.91 to 0.93, urgency 0.89 to 0.91,
  critical recall 0.85 to 0.86, duplicate pair F1 0.64 to 0.77, nothing lower. Note that the fake
  provider's rules are written while looking at this dataset, so these are regression guards (ai-eval.md).
- **Replay commands, tested on a stack with default ports** (5173, 8010, 3001, 9091; a separate
  compose project, so nothing of the developer's own stack was touched): `.\scripts\dev.ps1 up`,
  `seed` and `replay` all exit 0, and the replay finished with 600 of 600 sent, none refused and no
  warnings; Grafana's dashboard and Prometheus's counts (600) answered on their default ports. In
  that replay 13 of 98 area-only reports were flagged as possible duplicates (some are real repeats),
  where an earlier run of an earlier version of the scenario flagged 42 of 113. `make` is not
  installed on the Windows machine this was built on, so `make replay` was not run; it runs the same
  `docker compose exec` command.
- Checked after these changes: 742 backend tests, 174 frontend unit tests, and on a freshly seeded
  default-port stack `.\scripts\dev.ps1 e2e` passed (22 desktop and mobile, 2 replay, 3 offline).

## Phase 8: cloud deployment (2026-12-22)

The first part of this section was written before anything was applied: nothing had been created in
AWS and no AWS call had been made. What happened when it was applied is under "Applied to a real
account" at the end.

- **Terraform** (`infra/`): modules `budget`, `bootstrap`, `network`, `database`, `cache`, `queue`,
  `secrets`, `uploads`, `compute`, `frontend`, `monitoring` and `deploy` (the GitHub OIDC role);
  `envs/dev` and `envs/prod` wire them with small and large sizes, and `envs/budget` and
  `envs/bootstrap` are applied first and separately. `prod` exists to show the pattern and is never applied.
- **Checks:** `terraform fmt`, `init -backend=false` and `validate` for all four environments pass in
  CI, and so does Checkov (3.4.15). Checkov first failed 59 checks; two were fixed (HSTS preload, the
  zone filter) and the rest are skipped inline, each with its reason beside the resource: no customer
  keys, no automatic rotation, no WAF or access logs for a demo, HTTP between CloudFront and the load
  balancer in dev, and settings that dev and prod choose differently (multi-AZ, deletion
  protection, retention). `validate` proves the configuration is well formed, not that AWS accepts it.
- **App changes** (ADR-029): photos in S3 or a folder behind one interface (tested against a real S3
  server, moto); `CLIENT_ADDRESS_HEADER` for the per-address limits behind CloudFront; the sweeper's
  `--once` mode. The image starts with a read-only filesystem, as ECS will run it (a CI step).
- **Pipelines:** `ci.yml` gained Terraform, Checkov, a Docker build and smoke test, and a
  coverage artifact. `deploy.yml` (push to main, `dev` environment with a reviewer) builds once, pushes
  to ECR, registers revisions, **runs the migration and stops if it fails**, rolls out, publishes the
  frontend, invalidates CloudFront and smoke-tests `/readyz`. It is skipped until the repository
  variables from `terraform output github_variables` exist.
- **Honest numbers** (docs/runbook.md): the dev stack should cost about 0.15 USD an hour, about
  3.60 USD a day, and 110 USD a month if forgotten, which is four times the 25 USD budget. These are
  estimates from list prices, not measurements. Five interface endpoints cost about as much as a NAT
  gateway, so "no NAT" is a security choice here, not a saving; the plan assumed it saves money.
- **Found by reading the code against AWS, not by any tool:** the app's default queue address is the
  local one, so on AWS every service would have looked for a queue on `localhost`; the cloud now
  sets it empty and empty means the real SQS (a test keeps every variable Terraform sets in step
  with the app's settings). A CloudWatch alarm would have fired on every idle queue, because an idle
  queue sends no data; it now treats a gap as zero. Two others were fixed the same way: the
  `uploads` Terraform module was being ignored by git (CI caught it), and the settings
  listed in `.env.example` must include the new ones (a test caught it).
- **Run read-only, as ECS runs it:** a throwaway compose stack with the API, worker and sweeper on a
  read-only root filesystem took a simulated flood of 60 messages, all processed, with no
  permission errors, and `python -m worker.sweeper --once` ran and exited 0 in about a tenth of a
  second. The stack was removed afterwards.
- **Not done, on purpose:** `terraform apply`, a real deployment, the end-to-end run through
  CloudFront and its screenshots (all wait for approval), and a WAF, access logs and automatic
  secret rotation (skipped with reasons).

### Applied to a real account (2026-12-22)

The budget, the state bucket and lock table, and the whole `dev` stack (130 resources, region
`ap-southeast-2`) were applied to a real AWS account, each after a plan was shown and approved. The first
deploy was run from a laptop with `infra/scripts/deploy_local.py` (the GitHub Actions route needs
repository variables that were not set up).

- **What worked:** the migration task ran the three migrations, the seed task loaded the demo data (3
  organizations, 28 users, 20 camps, 40 requests), the API and worker became stable, and
  `/readyz` through CloudFront returned `{"database":"ok","redis":"ok","queue":"ok"}`. The public
  flood-status page showed the seeded numbers. A test report submitted through the public form
  (fake phone number) got a tracking code, reached the worker through SQS (`worker.request_created` in
  the worker log) and moved to "With a coordinator" on its tracking page. Afterwards both queues were empty,
  the dead-letter queue held nothing, all five alarms were OK and the sweeper schedule had run every minute.
  Screenshots: `docs/media/cloud-status.png`, `docs/media/cloud-home.png`.
- **What `validate` and Checkov could not see, and the real apply found:**
  - the budget would never have alerted on an account funded by credits (fixed earlier, and read back);
  - the account allows only one region, so the default moved from `ap-south-1` to `ap-southeast-2`;
  - a security group rule description with an apostrophe is rejected by EC2;
  - the first call to set up the ECS cluster's capacity providers came a moment before ECS had
    finished creating its own service-linked role and failed once; applying again fixed it (an extra
    resource I added for it was wrong, because ECS had already created the role, and was removed);
  - `rds.force_ssl` needs `apply_method = "pending-reboot"` in the code, or Terraform shows a change
    for ever.
- **A mistake of mine, recorded:** for part of the first apply, Terraform ran with the account's old
  `default` access key instead of the new sign-in, because the new profile had no region saved and its
  login quietly failed to refresh. It is the same account, so nothing landed in the wrong place, and
  the commands now stop if the new sign-in does not work and cannot reach the old key.
- **Not verified:** signing in as the demo coordinator, volunteer or camp manager on the cloud site
  (I did not type the demo password into a CloudFront address), the sign-in-dependent flows, photo
  upload to the real S3 bucket, the worker autoscaling policy under load (that is Phase 9), and
  GitHub-run CD. The browser pane reported a service worker registration error on the CloudFront
  address although `/sw.js` returns 200 with the right type; the cause is not established (it may be
  the pane), so offline mode on the cloud site is untested.
- **Destroyed the same day:** `terraform destroy` removed all 130 resources (exit 0). A sweep of the
  account afterwards found no RDS instance, cache, ECS cluster, load balancer, VPC, endpoint, NAT
  gateway, Elastic IP, queue, repository, CloudFront distribution, secret, log group, IAM role,
  OIDC provider, alarm or topic left; only the state bucket and the lock table remain (a few cents
  a month), plus the budget. The dev stack ran for about 25 minutes in total.

## Phase 9: proof and polish (2026-12-22)

### What was built

- **Load tests** (`loadtest/`): k6 scripts for the intake spike and the claim storm, five
  failure-injection scripts in PowerShell and bash, a runner (`loadtest/run.py`) that gives every
  scenario a fresh stack of its own (Compose project `reliefgrid-load`, other ports, so it never
  touches a stack you are using), a checker that reads the database
  (`backend/scripts/loadtest_verify.py`) and a report script that draws the charts
  (`loadtest/report.py`, standard library only).
- **Results**: [results.md](results.md) now has the table of proof targets, the load and chaos runs
  with charts, the claim storm, the machine and its limits.
- **README** rewritten (problem, a screenshot per role, diagram, results, decisions, run it, stack,
  testing, structure, roadmap) and new screenshots of the public page, camp manager and volunteer.

### What the load and chaos runs found

- 0 lost in every scenario, 0 double claims. The numbers are in `results.md`.
- **A real defect** (ADR-030): a busy duplicate message was left on the queue and ended in the
  dead-letter queue after a worker kill or a database restart, although the report was processed.
  Fixed, with a test, and both scenarios re-run: the dead-letter queue stayed empty.
- **A slow path (fixed afterwards, ADR-031):** while the queue was down, intake still answered 202
  but each request waited 2 s for the connection, so p95 intake was 2,021 ms in that run. A circuit
  breaker now skips the enqueue while the queue is known to be down; the same run gives a p95 of
  29 ms and 0 lost.
- **An existing flaky test:** `test_a_night_runs_through_the_real_routes` failed about half the time
  when the whole replay test file ran (it also failed with the original worker code, so it was not
  caused by the change above). It runs the night 3,000 times faster than real time, and the
  coordinator approves only what the worker has already processed. At 1,500 times it passed 5 runs
  of 5.

### Tests added

A worker test for the busy-copy rule, three tests for the queue-depth exporter (it had none), and
the tooling's own checks (ruff and mypy are clean on the new scripts). Backend coverage is in
`results.md`.

### Not done, and why

- **4.4 stays unticked:** the embedding model is not built into the Docker image, and a paid language
  model was never run. (The embedding model itself was run later, see below.)
- Tamil text has not been reviewed by a native speaker; the load tests used the fake AI provider;
  nothing was load-tested on AWS.

### The language model evaluation (2026-12-23)

- **Not run on Claude:** the Anthropic console showed a $0 balance, and a Claude Pro subscription does
  not pay for the API. The key worked, and the call was refused for credit. Nothing was spent.
- **Run on a local model instead:** `llama3.1:8b` through Ollama (ADR-032), first on a 50-message
  slice and then on all 330. The first run found almost nothing because the request left most fields
  optional; with every field required, the model is ahead of the keyword rules on critical recall
  and under-triage, level on vulnerable people and location, behind on needs, urgency and spam, and
  poor on Tanglish. Details and caveats: [results.md](results.md#language-model-evaluation-phase-9).
- **The first full attempt was lost** at message 175 when the session ended and killed the process;
  the runner saved nothing until the end. It now has `--checkpoint`, saved per message and resumable,
  with a test. The second attempt took about 3 hours.
- **Anthropic provider fixed from the docs (ADR-033):** it no longer sends `temperature`, it does not
  force a tool call on the models that reject one, and it names a refusal. It has still never made a
  real call, so this is checked against recorded-shape tests only.
- **Tamil review made ready:** `docs/review/` has a sheet of all 741 screen strings (the 230 urgent
  ones first) and one of the 82 Tamil evaluation messages, and `scripts/tamil_review.py apply` takes
  a reviewer's corrections into `ta.json` or refuses all of them if one would break a placeholder.
  A consistency check of the Tamil found the main terms uniform and no informal forms, and left 36
  rows with a question for the reviewer (the level "High" and the heading "Urgency" are the same
  word, "request" and "report" share a word, and so on). No Tamil was changed. A native speaker has
  still not looked at any of it.
- **A real embedder was scored (ADR-034):** the multilingual MiniLM model through fastembed, on all
  330 messages with the keyword reader. Duplicate pair F1 is 0.742 at the 0.90 cut-off against 0.766
  for the fake embedder: no improvement, and the earlier expectation that it would help was wrong.
  Not yet tried with the language model's summaries, which would take about 3 hours.
- **Open:** Claude; the real embedder with the language model's summaries; fastembed in the image.
