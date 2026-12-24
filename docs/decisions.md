# Architecture decision records

Each record: context, decision, consequences. Deviations from `PLAN.md` or `docs/spec.md` are
recorded here.

## ADR-001: 384-dimension embeddings

- **Context:** the spec uses `VECTOR(1536)`, which ties the schema to one paid embedding API.
- **Decision:** use `VECTOR(384)` with a free local multilingual model as the default. An OpenAI
  embedder can request `dimensions=384`.
- **Consequences:** no API key or cost for local runs, a smaller HNSW index, and a provider can be
  swapped without a migration. Quality is checked by the Phase 4 eval.

## ADR-002: gazetteer-first geocoding

- **Context:** public Nominatim allows 1 request per second and is unsuitable for tests or load runs.
- **Decision:** look up a bundled Chennai gazetteer first, then Nominatim, then give up and send the
  request to human review.
- **Consequences:** tests and demos work offline and are deterministic. The gazetteer has to be
  maintained.

## ADR-003: FakeProvider is the default development provider

- **Context:** contributors and CI must not need a paid API key.
- **Decision:** `LLM_PROVIDER=fake` by default. The fake is a deterministic keyword extractor and
  doubles as the eval baseline.
- **Consequences:** `docker compose up` works with no secrets. Real-model quality is only measured
  by an explicit, approved eval run.

## ADR-005: database image built on the official postgres image

- **Context:** the plan builds on `postgis/postgis:16-3.4`. That image is Debian bullseye, and
  `apt.postgresql.org` no longer serves `bullseye-pgdg`, so installing pgvector fails.
- **Decision:** build from `postgres:16-bookworm` and install `postgresql-16-postgis-3` and
  `postgresql-16-pgvector` from the PostgreSQL package repository.
- **Consequences:** same Postgres major version and extensions. No preinstalled tiger or topology
  schemas, and extensions are created only by the migration.

## ADR-006: host ports avoid common defaults

- **Context:** ports 8000, 3000, 9090 and 6379 are often taken by other local projects.
- **Decision:** default host ports are API 8010, Postgres 5433, Redis 6380, ElasticMQ 9324. All are
  overridable in `.env`. Ports bind to 127.0.0.1 only.
- **Consequences:** ReliefGrid can run next to other stacks. Container-internal ports are standard.

## ADR-007: audit events carry trace_id

- **Context:** the plan requires one `trace_id` to be followed from intake through to the audit log,
  but the data model has no column for it.
- **Decision:** add `audit_events.trace_id TEXT` in the initial migration.
- **Consequences:** a request's whole journey can be queried, not only read from logs.

## ADR-008: no `failed_retryable` processing status

- **Context:** plan §9.1 step 1 selects `failed_retryable` messages, but the schema and step 10
  only use `pending`, `processing`, `processed` and `failed`.
- **Decision:** keep the four statuses. A retryable failure returns the message to `pending`;
  `failed` means attempts are exhausted.
- **Consequences:** one status enum, matching the spec.

## ADR-004: refresh tokens are opaque, rotated, and kept in an httpOnly cookie

- **Context:** the spec says "JWT access and refresh tokens"; the plan leaves browser storage to be
  chosen and asks for rotation with reuse detection.
- **Decision:**
  - The access token is a 15-minute JWT. The refresh token is a random string, stored only as a
    SHA-256 hash, because it must be looked up to be revocable.
  - Login and registration set it as an httpOnly, SameSite=Strict cookie scoped to `/api/v1/auth`,
    and also return it in the body for non-browser clients.
  - A refresh made with the cookie returns no refresh token in the body.
  - Presenting an already-used token revokes every token from that login.
  - `POST /auth/logout` is added, since a page cannot clear an httpOnly cookie itself.
  - Login accepts a phone number or an email, because the demo accounts are email-style.
- **Consequences:** page scripts cannot read a long-lived credential. The frontend must send only
  one refresh at a time, or it will trip reuse detection.

## ADR-009: `raw_messages.requeued_at` for the sweeper

- **Context:** the sweeper re-enqueues old pending messages. Judged by `received_at` alone, a message
  behind a slow queue would be enqueued again every minute.
- **Decision:** add `requeued_at` (migration 0002). The sweeper picks messages by
  `coalesce(requeued_at, received_at)`, stamps them under `FOR UPDATE SKIP LOCKED`, commits, then
  enqueues. A failed enqueue clears the stamp.
- **Consequences:** each overdue message is enqueued at most once per age window, even with several
  sweepers. Duplicates remain harmless because processing is idempotent.

## ADR-010: without AI, every submission goes to review (superseded by ADR-016)

- **Context:** Phase 2 has no extraction, so nothing has judged urgency or whether a report is real.
  Form reports could be published to volunteers directly, but Phase 3's flow expects review.
- **Decision:** all channels create requests as `needs_review`, urgency `medium`, with the reason
  "Not yet assessed" and review flags (`low_ai_confidence`, plus `no_location` when it applies). A
  map pin has geocode confidence 1.0; a place name found in typed text has 0.7.
- **Consequences:** no unassessed report reaches volunteers. Phase 4 replaces `worker/interpret.py`.

## ADR-011: a request needs a location before it is approved

- **Context:** volunteers find tasks by distance. An SMS approved without a location was open but
  appeared in nobody's search, and the live map could not show it.
- **Decision:** SMS and WhatsApp text is matched against the gazetteer, as a typed address already
  was (confidence 0.7). Approving a request that still has no location is refused with
  `409 location-required`; the coordinator adds a map pin first.
- **Consequences:** every open request can be found. A message naming two places gets one of them,
  which the coordinator sees in review. Phase 4's geocoder replaces the simple match.

## ADR-012: unstorable characters and login attempts

- **Context:** a NUL character or half an emoji caused a server error and lost the report. Login
  accepted unlimited password guesses.
- **Decision:**
  - Reports (form and webhooks) have those characters removed and are kept. Anywhere else the
    request is refused with `422`.
  - Login is limited per minute to 10 tries for one account from one address, and 30 from one
    address. It is not limited per account alone, so a stranger cannot lock a coordinator out.
- **Consequences:** someone using many addresses can still guess slowly. Behind a proxy the API must
  be told to trust it (`FORWARDED_ALLOW_IPS`), or all visitors share one limit.

## ADR-013: which shared components wait for their phase

- **Context:** the design system lists every shared component, including ones with nothing to do yet.
- **Decision:** `SyncIndicator` arrives with the offline outbox (Phase 5), `LanguageToggle` with
  translations (Phase 6) and `ClusterHullLayer` with duplicate clusters (Phase 4). Components follow
  the shadcn pattern (local source over Radix primitives) and are written by hand, so no generator
  output needs maintaining.
- **Consequences:** no dead controls in the interface.

## ADR-014: how the live feed is filtered and kept honest

- **Context:** the plan says to validate the token on connect and send each client only what it should
  see. Events carry the reporter's phone number, and a socket can outlive the token that opened it.
- **Decision:**
  - The token is checked after the socket is accepted, so a browser can read the 4401 close code.
  - Phone numbers are removed per recipient, with the same rule as the REST API (`requests/visibility.py`).
    Volunteers get requests within 10 km of their last known position, plus ones they hold, plus
    ones they have just lost (`notify`, never sent to clients).
  - A connection ends with 4401 when its access token expires or its user is deactivated or
    changes role (checked every 20 s). The client refreshes and reconnects.
  - Every connection has its own bounded queue. One that falls 500 messages behind is closed with
    1013 and refetches, so a slow browser never delays the rest.
  - If the Redis subscription fails, every connection is closed, because events may have been missed.
    Clients also refetch every 60 s as a last safety net.
  - `stats.tick` is computed in each API process for its own coordinators and never published on Redis.
  - Access logs redact `token=`; a test connects and checks the log line.
- **Consequences:** the feed is at-most-once; correctness comes from refetching after any
  reconnect, not from the feed. `volunteer.moved`, `camp.updated`, `request.merged` and
  `replay.progress` are added with the features that produce them.

## ADR-015: how the dashboard holds its data

- **Context:** the plan asks for a virtualised, filterable list, a map, a review queue and a ticker
  that all stay current from one live feed.
- **Decision:**
  - One query holds the board: every active request plus the newest 200 closed ones. The list,
    the review queue, the map and the counters are all views of it, and each event patches it by id,
    ignoring anything older than the version already held. Filters therefore run in the browser and
    are instant; the cost is that the Requests tab cannot page through the full closed history. That
    history arrives with the reports screens, which will query it.
  - The access token lives only in memory; the refresh token is an httpOnly cookie. On load the app
    asks the server for a new access token, and `localStorage` holds only a hint that a session
    exists. A refresh is shared across tabs (`navigator.locks`) so rotation does not look like theft.
  - The `M` (merge) shortcut is not built: duplicate detection is Phase 4, and a shortcut for an
    action that does not exist would be a dead control (as in ADR-013).
  - Marker icons are drawn on a canvas and supplied to MapLibre once the map loads and whenever it
    asks for one, so no image files are needed and a theme change cannot lose them.
  - The browser tests use a blank map style, so they never request tiles from a public server.
- **Consequences:** a coordinator's view is correct after any reconnect, because the first thing
  the client does on every hello is refetch.

## ADR-016: how the AI pipeline is built

- **Context:** Phase 4 replaces the "everything goes to review" shortcut of ADR-010 with reading,
  locating, scoring and grouping every report, and it has to stay safe when the text is hostile and
  runnable without any paid service.
- **Decision:**
  - The model fills a validated schema and nothing else. It has no urgency field: ten fixed rules
    (`ai/urgency_rules.py`) set it, and the rule that fired is stored with the request. A message
    that says "mark this critical" is only text to be read.
  - The message goes to the model inside `<message>` tags with the tag characters escaped, under a
    system prompt that calls it untrusted data. Form fields the person filled in always win.
  - `LLM_PROVIDER`, `EMBEDDER` and `GEOCODER` choose the parts; all default to ones that need no key
    (`fake`, `fake`, `gazetteer`). Anthropic and OpenAI are called with `httpx` rather than their
    SDKs, so tests can answer with recorded response shapes and CI never makes a live call.
  - The built-in keyword reader never decides that all is well. A need the sender rules out ("no
    rescue needed") is dropped, but its confidence is capped below the routing threshold, as is a
    message saying they are safe now, so both wait for a person.
  - A pin outside Greater Chennai is kept, with low location confidence and the review reason
    `outside_service_area`: losing a report is worse than checking a strange one.
  - The demo requests are seeded with what the pipeline would have recorded (evidence, location
    source, embedding), using the keyword reader so that seeding calls no model.
  - Not done: the plan asked for the `fastembed` model to be built into the image. It is not, so
    `EMBEDDER=fastembed` fails at start-up under docker compose.
  - `fastembed` is an optional extra (`uv sync --extra embeddings`) because it pulls in a model
    download and a large runtime. The 384-dimension column (ADR-001) accepts any of the three embedders.
  - The pipeline itself (`ai/pipeline.py`) never touches the database. Duplicate search, routing,
    the insert and the audit entry happen in the worker's one transaction.
  - Duplicates need cosine similarity of at least 0.85, within 500 m and 6 hours, on a request that
    is not finished (all three are settings). Without a location only the same phone number matches.
  - The quotes the model gives as evidence, and where a location came from, are stored on the request
    (`ai_evidence`, `geocode_source`, migration 0003) so the explain panel can show them later.
  - Pipeline steps are published as `pipeline.step` events only when `DEMO_MODE` is on.
- **Consequences:** a wrong extraction can lower urgency but never invent it from an instruction.
  The 0.85 cut-off was chosen for real embeddings, on the expectation that the fake embedder is
  noisier. Scored later with a real model, it was not (ADR-034).

## ADR-017: merging duplicates

- **Context:** a cluster is created automatically but only a person decides what is really the same
  incident.
- **Decision:**
  - A duplicate stays in review (`possible_duplicate`) with `is_primary = false`. Merging marks it
    `merged`, keeps it in the cluster, and gives the primary the larger `people_count` (not the sum,
    since two people reporting one family are not two families) and the union of `vulnerable`.
    Both reports get an audit entry and the primary's gets a note of what changed.
  - "Not a duplicate" takes a report that is still waiting out of its cluster and makes it a
    primary again. A cluster left with one member is dissolved.
  - A merge is final, like every other finished status (the table in `state_machine.py` and its test say
    merged requests never move again). Undoing one would also mean taking the combined head count
    and vulnerable groups back off the primary, which cannot be done safely if the primary has been
    edited since. The confirmation is the explicit "Merge selected" / "Merge all" buttons, and a
    wrong head count on the primary can be corrected by editing it.
  - A request that a volunteer holds cannot be merged.
  - Urgency is not recomputed after a merge: a coordinator may already have changed it by hand.
- **Consequences:** a wrong merge cannot be reverted from the dashboard; the audit trail records
  both sides so it can be reconstructed.

## ADR-018: how offline work is synced

- **Context:** a volunteer's phone loses its signal while the control room keeps changing things.
- **Decision:**
  - Every change is written to the phone's database first, with an id made there. The server uses
    that id as the primary key of `task_updates`, so sending a change twice does nothing the second
    time, even when both copies arrive at once.
  - The server judges each change against the task as it is now. If the volunteer no longer holds
    it, or the status has moved past it, the answer is `rejected` with the current copy, which
    replaces the phone's. Refused changes are still stored, so a coordinator can read what the
    volunteer reported.
  - A note or photo on its own is marked `note_only` and says nothing about the status. Without
    this (the plan's items only carry a status), a note written before a coordinator moved the
    task on would be refused as an attempt to move it back.
  - Claiming needs a connection and is never queued: two people must not both believe a task is
    theirs.
  - Tombstones: the phone sends the ids it holds (`known`), and the answer lists those it may no
    longer see. The server keeps no record of what each phone has.
  - A photo is uploaded before the change that mentions it, is kept as first sent, and never holds
    up a status change. It is read only with a token, by coordinators and its sender.
  - With Background Sync, an open page does the sending; the service worker sends by itself only
    when no page is open, so that two places never renew the session at once.
- **Consequences:** the phone's clock orders that phone's own changes and nothing else. A volunteer
  who is offline for over seven days has to sign in again before the queue is sent; it is kept.

## ADR-019: what the installed app keeps on the phone

- **Context:** the app must open and be useful with no signal, without storing more than it needs.
- **Decision:**
  - A volunteer's name and role are remembered so that the app opens offline. Tokens are still
    never stored (ADR-004).
  - Tasks, including the phone numbers of those the volunteer holds, are in IndexedDB and are
    erased on sign-out or when somebody else signs in.
  - The service worker's API cache serves only the volunteer app's own reads. Sessions and `/sync`
    are never cached: a cached answer there would look like a connection. A coordinator is never
    served an old answer.
  - "Download my area" fetches 5 km around the volunteer from zoom 12 up to 16 or the basemap's
    last level, whichever is lower (CARTO's stops at 15), at most 1,500 tiles.
  - Lighthouse no longer has a PWA category, so "installable" is checked with Chrome's own
    installability check, in a browser test.
- **Consequences:** the development server has no service worker. Offline mode is tried with the
  built app (`dev.ps1 pwa`), and the deployed site gets it in Phase 8.

## ADR-020: languages

- **Context:** the people who need this speak Tamil first. Every word on every screen has to exist
  in both languages, and stay that way as screens are added.
- **Decision:**
  - i18next with both languages bundled, so that switching needs no request and works offline.
    The choice is kept in `localStorage`; a first visit follows the browser.
  - Words in tables (`URGENCY`, `STATUS_LABEL`, the review reasons) are getters, so they follow the
    language without every caller passing it.
  - A lint rule forbids literal text in screens; a test checks `ta.json` against `en.json` for
    missing keys, placeholders and plurals.
  - The API stays in English. The sentences people meet often (urgency reasons, refused phone
    changes, common errors) are translated on the client; in English the server's own sentence is
    always shown, because it names the specific thing that was wrong.
  - The service worker never imports language code.
- **Consequences:** the Tamil needs a Tamil speaker's review ([i18n.md](i18n.md)). Server sentences
  for rarer errors are English in Tamil mode until the API itself is translated.

## ADR-021: how camp counts change

- **Context:** two people at a gate, or two phones, can change a camp's count at the same moment.
  A phone sending "the count is 41" would erase the other's change.
- **Decision:**
  - The stepper sends an amount ("+3"), not a total. The server applies it to the row it has
    locked, so both phones count. An absolute value is also accepted for corrections.
  - The most a camp can record is 120% of its beds; anything over 100% is flagged as over capacity.
  - A manager can change only their own camp; one camp has one manager. Coordinators and admins
    can change any.
  - Presses show at once on the phone and are sent as one change after half a second of quiet.
  - Alerts on the coordinator's screen fire only when a count crosses a line, so a camp that stays
    full does not raise the same alert at every update.
- **Consequences:** a refused change (over the limit) is shown on the phone, and the number
  returns to what the server holds.

## ADR-022: what the public status page shows

- **Context:** anyone can open `/status`, so it must not help find a person or reveal what
  someone reported.
- **Decision:** only counts by neighbourhood, with the neighbourhood's centre rounded to two
  decimals (about a kilometre); camps as three words, not numbers; only open, held and resolved
  requests counted. No names, phones, descriptions, request ids or camp coordinates. The answer
  may be cached for ten seconds.
- **Consequences:** a test walks the whole JSON against a list of forbidden keys and a phone-number
  pattern, and a second test proves the walker catches each kind of leak. A neighbourhood with one
  request still shows a count of one, which is a small disclosure; the page does not hide small
  numbers.

## ADR-023: changes an administrator cannot take back by accident

- **Context:** the user list saved a change the moment a control changed. One press of an arrow key
  on a focused role list made a volunteer an administrator, and giving a camp to a new manager
  removed the old one without a word.
- **Decision:**
  - A row holds its changes until Save, then lists them (and what follows from them) to be
    confirmed.
  - The API refuses to take a camp from its manager unless the request says `replace_manager`; the
    refusal names them. The manager who loses a camp gets their own audit entry.
  - The same applies to a new account created with that camp.
- **Consequences:** two clicks for every change on a screen used rarely. A script that moves camps
  between managers must say that it means to.

## ADR-024: the flood replay goes through the front door

- **Context:** a demo that writes rows straight into the database would prove nothing about the
  pipeline and would hide any problem in it.
- **Decision:**
  - The replay is a seeded generator (`app/demo/replay/scenario.py`) and a driver that sends every
    message through the real form and signed webhook endpoints, and moves 25 volunteers and the
    coordinator through the real API with their own tokens. It runs as a background task of the API
    process, only when `DEMO_MODE=true`, and one at a time (a Redis lock).
  - A replay sends hundreds of reports from a few addresses in minutes, which the intake limit
    exists to refuse. A form request carrying a correct webhook signature skips the per-address
    limit, and only that limit; the signature is the same secret the webhooks already trust, and it is
    checked only in demo mode.
  - Starting a replay first deletes the previous replay's reports (found by their idempotency key
    prefix), taking the same advisory lock the worker takes so that a message still being processed
    cannot lose its row mid-write. Reports that real people filed are never deleted, even if they
    joined a replayed cluster; the cluster is repaired instead. The audit log is left alone.
  - Pins are drawn so that the nearest gazetteer place to a pin is the place named in its text.
    Without this, a report said to be from Mudichur showed a neighbour's name in the dashboard.
- **Consequences:** the replay exercises the intake limit, queue, worker, duplicate detector, live
  feed and claim races as real traffic would. A night is reproducible from its seed, and the unit
  tests pin its shape (about 15 % repeats, a few spam messages, a peak in the small hours).

## ADR-025: queue depth comes from a small exporter, not from the API

- **Context:** SQS has no metrics endpoint, and the API and worker only know what they have handled.
  The queue's depth and the dead-letter count are the figures that show a backlog or a poison message.
- **Decision:** `worker/exporter.py` reads the queue attributes every two seconds and serves them as
  `sqs_queue_messages{queue,state}`. If SQS cannot be read it removes the figures rather than
  leaving the last one, so a dashboard shows "no data" instead of a calm lie. Prometheus and
  Grafana are pinned by digest, bind to this machine only, and Grafana has no sign-in but is
  read-only and has its update checks, analytics and plugin downloads switched off.
- **Consequences:** CloudWatch replaces all three in Phase 8; the metric names the dashboard uses
  stay the same for the API and worker.

## ADR-026: the README animation is made from screenshots

- **Context:** the plan asked for Playwright video converted with ffmpeg. Playwright's own ffmpeg is
  not installed here and downloading it was not agreed.
- **Decision:** the recording spec takes a screenshot every couple of seconds of the real
  three-minute replay and encodes them with the `gifenc` library already used for the offline
  animation (one shared palette, changed pixels only). There is no MP4.
- **Consequences:** a GIF of about fifteen seconds showing the whole night. Anyone with ffmpeg can
  still record a video with `video: 'on'`; nothing else depends on this choice. The committed file
  keeps 22 of the 31 recorded frames, shown longer, to stay under the repository's 1000 KB limit.

## ADR-027: reports that name only a neighbourhood must be more alike to match

- **Context:** the flood replay showed the duplicate detector (ADR-016) flagging many unrelated
  SMS and WhatsApp reports. A report that names "Velachery" is placed at the neighbourhood's centre,
  so every such report is "within 500 m" of every other, and only the words are left to tell two
  households apart. In a replay, 42 of 113 reports without a pin were flagged against unrelated
  ones, but 9 of 388 pinned ones. The evaluation already said the same: every message in its set is
  area-only, and at 0.85 its duplicate precision was 0.49.
- **Decision:**
  - Two map pins keep the 0.85 cut-off, and so do one caller's own repeats (same phone number).
    When either report only names a neighbourhood, the cut-off is `dedup_area_similarity`, 0.90.
  - 0.90 was chosen from a sweep over three seeded replay nights (591 reports each, fake embedder).
    Wrongly flagged area-only reports fell from 21 to 26 % at 0.85 to 4 to 9 % at 0.90, while the
    true repeats caught fell from 90 to 94 % to 70 to 82 %. Above 0.92 too many true repeats are lost.
  - The evaluation scores duplicates at this cut-off, because all its messages are area-only. Its
    duplicate pair F1 rose from 0.64 to 0.77, and the CI baseline was rewritten.
  - The fake extractor also learned two phrasings it missed (nothing to eat, "not eaten",
    "starving"; the Tamil word for ambulance), with tests that "already eaten" and "no ambulance
    needed" are still not requests.
- **Consequences:** fewer false "possible duplicate" flags in the review queue, and some true area-only
  repeats are no longer caught; a coordinator can still merge them by hand (ADR-017). The numbers
  come from the fake embedder. A real embedding was scored later and was no better, with the
  same best cut-off (ADR-034); the value stays a setting.

## ADR-028: the AWS shape (one origin, no NAT, nothing public but CloudFront)

- **Context:** the plan asks for ECS Fargate, RDS, ElastiCache, SQS, S3 and CloudFront, cheap enough
  to leave for a day, and safe to publish as code.
- **Decision:**
  - **One origin.** CloudFront serves the built app from a private S3 bucket (origin access control)
    and forwards `/api/*`, `/readyz` and `/healthz` to the load balancer, with every viewer header, so
    WebSockets work and the app needs no API address or CORS. Paths that are not files fall back to
    `index.html` through a CloudFront function on the app's behaviour only: a distribution-wide error
    page would also turn the API's 404s into `index.html`.
  - **The load balancer cannot be used directly.** Its security group admits CloudFront's managed
    address list only, and its listener answers 403 unless the request carries a secret header that
    CloudFront adds. The secret lives in Terraform state and in CloudFront's configuration, because
    CloudFront can only take it as plain configuration.
  - **No NAT by default; interface endpoints instead.** Tasks sit in private subnets with no route to
    the internet. This is a security choice and **not a saving**: five interface endpoints cost about
    as much as a NAT gateway (docs/runbook.md). `use_nat` flips it for a paid LLM or Nominatim.
  - **Secrets Manager holds the secrets; each service gets only its own.** Every deployed process
    needs `JWT_SECRET` and `WEBHOOK_SECRET` because settings refuse to start without them, so the
    worker and migration get those too, and nothing else they do not use. The connection strings
    (`ssl=require`, `rediss://`) are built by Terraform from the generated passwords.
  - **AWS-managed keys, no customer keys, no automatic rotation.** A customer key is 1 USD a month
    each and, once destroyed, makes data unreadable; rotation needs a Lambda per secret. Checkov flags
    both; each is skipped inline with that reason. Rotation is a documented `-replace` plus redeploy.
  - **Terraform creates services, CD runs them.** Services ignore `task_definition` and
    `desired_count` after creation. CD registers a revision per build that differs only in its image
    (`infra/scripts/register-revision.sh`), and rolling back is pointing the service at an earlier
    revision. The price: a task setting changed in Terraform reaches running tasks at the next deploy.
  - **CD has no keys.** GitHub proves who it is with an OIDC token; the role trusts only this
    repository and only jobs in the `dev` environment (which has a required reviewer).
  - **Autoscaling on backlog per worker.** Messages waiting divided by workers running, target 50,
    using Container Insights' `RunningTaskCount`, so the minimum is 1 (a divide by zero otherwise).
    Dev workers run on Fargate Spot: an interrupted worker's message returns to the queue.
  - **The budget and bootstrap use local state** (gitignored), applied first and separately.
- **Consequences:** `terraform validate` and Checkov pass in CI, which proves the configuration is
  well formed and passes policy, not that it works on AWS. The `dev` stack was then applied once to a
  real account (2026-12-22, 130 resources), worked through CloudFront, and was destroyed the same day;
  what that apply found is in `docs/progress.md`. A forgotten dev stack costs about 3.60 USD a day, so
  teardown is part of the procedure.

## ADR-029: three changes to the app so that it runs on AWS

- **Context:** several API tasks share no disk, a scheduled task must end, and behind CloudFront every
  connection comes from the load balancer.
- **Decision:**
  - **Photos go to S3 when `UPLOAD_BUCKET` is set,** and to the folder otherwise. One `PhotoStore`
    interface has both; the API proxies reads, so the access rules (a volunteer sees their own, a coordinator all) are unchanged and
    the bucket is never public. The code that records an update asks the store whether the photo
    arrived. Tested against an S3 server (moto, over HTTP) as well as the folder.
  - **The visitor's address comes from a named header.** `CLIENT_ADDRESS_HEADER` is
    `CloudFront-Viewer-Address` in the cloud and unset elsewhere. Without it everyone shares the
    load balancer's address and the 10-a-minute form limit would lock out the whole site. The header is
    trusted only because the load balancer accepts nothing but CloudFront; the setting says so.
  - **`python -m worker.sweeper --once`** makes one pass and exits, which is what the EventBridge
    schedule runs every minute. The long-running mode is unchanged and still used by compose.
- **Consequences:** the API task role can read and write `photos/*` in one bucket and nothing else.
  `s3:ListBucket` on that prefix is needed too, or a missing photo looks like "forbidden" rather
  than "not there". The sweeper costs one small task a minute, about 9 USD a month if left running.

## ADR-030: a message that is already being processed is dropped, not left on the queue

- **Context:** when a worker takes a message, the database row moves from pending to processing. A
  second copy of the same message (a redelivery after a slow or killed worker) finds the row
  "processing" and cannot take it. The worker used to leave that copy on the queue, to be tried
  again after the visibility timeout. The first full chaos runs showed the result: kill a worker, or
  restart Postgres, under load, and nine copies came back every minute, were refused each time, and
  after five deliveries moved to the dead-letter queue. All nine reports were processed correctly in
  the end, so the "dead-letter queue is not empty" alarm would have fired for nothing.
- **Decision:** the worker deletes a copy it cannot take. This loses nothing: if the worker holding
  the row is alive it finishes, and if it died, the sweeper frees the row after
  `SWEEPER_PROCESSING_TIMEOUT_SECONDS` (300 s) and enqueues the message again.
- **Consequences:** the dead-letter queue now holds only messages that failed. Recovery after a
  killed worker is unchanged at about 5 to 6 minutes, set by the processing timeout: a shorter
  timeout recovers sooner but would treat a slow worker as a dead one and let two process one
  message (the conditional update still prevents a double request, but the work is wasted). Both
  scenarios were run again from fresh stacks after the change; see
  [docs/results.md](results.md#a-defect-the-chaos-runs-found).

## ADR-031: a circuit breaker on the intake enqueue

- **Context:** intake stores a report, then enqueues its id. When the queue was down every request
  still tried, and each waited the 2 s connection timeout before giving up. The reports were safe
  (the sweeper enqueues what never reached the queue) but p95 intake rose from about 24 ms to
  2,021 ms in the load test, and under more load the waiting requests would have used up the
  server's connections.
- **Decision:** `CircuitBreaker` (`app/queue/breaker.py`), one per API process, held by the queue
  client. After 3 failed enqueues in a row it opens, and enqueues are skipped at once for 10 s
  (counted in `queue_enqueue_skipped_total`). Then one request is let through as a trial; success
  closes it, failure opens it for another 10 s. Only intake uses it. The worker and sweeper read and
  send as before, so recovery is not held back.
- **Why skipping is safe:** the message is committed before the enqueue, and a pending message
  older than 120 s is enqueued by the sweeper. Skipping only moves the enqueue from "now" to
  "within about 3 minutes", which is what already happened to a message whose enqueue failed.
- **Consequences:** reports that arrive just after the queue returns may wait for the sweeper
  instead of going straight in (up to the 10 s cooldown's worth). The thresholds are constants, not
  settings; nothing needed them to be tunable yet.

## ADR-032: the OpenAI-style provider can talk to a server on this machine, and requires every field

- **Context:** the plan asked for a real language model scored against the keyword baseline.
  Anthropic's API needs paid credits the account does not have, but Ollama is installed with
  `llama3.1:8b`, and it speaks the OpenAI chat protocol.
- **Decision:** `OPENAI_BASE_URL` (default OpenAI) and `LLM_TIMEOUT_SECONDS` (default 20) are
  settings, so `LLM_PROVIDER=openai` works against any server with that protocol, and the evaluation
  runner treats a model served from localhost as free (no `--confirm-paid`). The request now lists
  every property of the extraction schema as required; null is still a valid answer. The answer is
  validated with Pydantic exactly as before.
- **Why required:** with only three required fields, the 8B model returned just those on every
  message (needs F1 0.04). With all required it reached 0.75. Optional fields are fine for a model
  that is forced to call a tool; they are not for one that is forced to fit a schema.
- **Consequences:** a local model on a CPU takes 25 s or more a message, so a full 330-message run
  is about 3 hours; the runner has `--checkpoint` to save each message and resume after an
  interruption.

## ADR-033: the Anthropic provider follows the current API documentation

- **Context:** the provider was written from memory and never run, because the account has no
  credits. Reading the current documentation found three problems for the default model
  (`claude-haiku-5-5`) and its neighbours.
- **Decision:** (1) `temperature` is no longer sent: Haiku 5.5 says to omit it and API version
  2026-10-21 returns a 400 for it. The version header stays `2023-06-01`, which still works.
  (2) A forced tool call returns a 400 on Sonnet 5.5 and 5.6, Opus 5.5 and 5.6, Fable 5.1 and 5.2
  and Mythos 5.1 and 5.2, so for those models `tool_choice` is `auto`, the message says to call the
  tool, and `max_tokens` is 4096 because thinking counts towards it. Haiku 5.5 and the other models
  keep the forced call. (3) `stop_reason: "refusal"`, which arrives as a normal 200, becomes an
  error that names the category instead of "no tool call".
- **Consequences:** the model list is a prefix list in `ai/providers/anthropic.py` that will go
  stale as models are released; a new model that rejects forced calls will fail with a 400 until it
  is added. All of this is checked only against recorded-shape tests, not the live API. Dropping
  `temperature` also means answers are no longer pinned to the same output for the same message.

## ADR-034: a real embedding model was scored, and it did not improve duplicate detection

- **Context:** the documents expected a real embedding model to separate close incidents better than
  the hashing "fake" embedder (ADR-016, ADR-027). It had never been run. The project's own model,
  `paraphrase-multilingual-MiniLM-L12-v2` (384 numbers, so the database column fits), was run through
  `ai.eval.run_eval --embedder fastembed` on all 330 messages with the keyword reader. fastembed
  downloaded a quantized build, 241 MB on disk in the system temp folder.
- **Result:** no gain. At the 0.90 cut-off in use, duplicate pair F1 is 0.742 (precision 0.71,
  recall 0.78) against 0.766 for the fake embedder. At 0.85, precision is 0.48 against 0.49. The
  best cut-off for both is 0.95 (F1 0.777 against 0.795), and at 0.98 they are identical.
- **Probable reason, not tested:** what is embedded is the reader's English summary plus the place
  name, not the raw message. With the keyword reader those summaries are near-identical for one
  incident however it was first written, so word overlap does most of the work and a model that
  understands meaning has little to add.
- **Not covered:** the real embedder with the language model's summaries. The fake embedder scores
  those 0.02 because the model words each summary differently, so this is where a model of meaning
  could matter. It needs another full run of the language model, about 3 hours.
- **Decision:** nothing changes. The cut-off stays 0.90 and the default embedder stays `fake`;
  `fastembed` stays optional and out of the Docker image.
- **Consequences:** the earlier statement that a real embedding "should improve" duplicate
  precision was wrong for this setup. The 0.90 cut-off is now measured with two embedders and is
  not far from the best on either.
