# Measured results

Only numbers that were actually measured go here, with how to reproduce them. Every figure comes
from one laptop (see [the load-test machine](#the-machine-and-what-it-does-not-show)), not from a
deployed service.

## The proof targets at a glance

| # | What it proves | Target | Measured | Where |
|---|---|---|---|---|
| 1 | Unit and integration tests against real PostGIS and pgvector | 85% or more on the five named packages | 95.7% overall; each of the five packages 88% to 99% | [coverage](#test-coverage-phase-9) |
| 2 | 100 volunteers claim one task, 20 times | 0 double claims | 0 double claims, 20 of 20 rounds had one winner | [claim](#concurrent-claim-2026-12-13-phase-2) |
| 3 | The same message processed more than once | 1 help request | 1 (redelivered 3 times; 2 workers at once, 10 times) | `test_worker.py` |
| 4 | A dropped or stuck message | 100% recovered | recovered in every test, and in every chaos run below | `test_worker.py`, [chaos](#failure-injection-phase-9) |
| 5 | Every role against every route | all forbidden combinations denied | enumerated from the app's own routes | `tests/security/` |
| 6 | Report to coordinator's map | under 2 s | 169 to 429 ms | [live update](#live-update-latency-phase-3) |
| 7 | Report, review, claim, resolve in a browser | passes in CI | passes | `happy-path.spec.ts` |
| 8 | AI extraction, urgency and dedup | real numbers, LLM against baseline | all 330 messages, keyword rules against a local language model (llama3.1:8b): needs F1 0.93 against 0.77, urgency 0.91 against 0.85, critical recall 0.86 against 0.91. Anthropic's API was not run (no credits) | [AI](#language-model-evaluation-phase-9) |
| 9 | Work offline, reload, reconnect | 0 lost, 0 duplicated | 0 and 0 | [offline](#offline-sync-2026-12-17-phase-5) |
| 10 | The public page leaks nothing personal | 0 personal fields | 0 | `test_public_status.py` |
| 11 | axe on the main screens | 0 serious violations | 0 serious or critical | `a11y.spec.ts` |
| 12 | 10,000 requests in 10 minutes with a 3x burst | 0 lost, p95 intake under 300 ms | 0 lost of 9,999 acknowledged, p95 24.3 ms | [flood load](#flood-load-phase-9) |
| 13 | Workers, database and queue failing under load | 0 lost, 0 duplicated, time to drain reported | 0 lost, 0 duplicated in four scenarios; 78 s to 342 s to drain | [chaos](#failure-injection-phase-9) |

Row 8 is met in part: a real language model was compared with the keyword baseline on all 330
messages, but it was a small model on this machine, not Claude or GPT (see
[below](#language-model-evaluation-phase-9)). Everything else was measured as stated.

## Concurrent claim (2026-12-13, Phase 2)

100 different volunteers claim the same open request at the same moment, each on its own database
connection, against a real Postgres. Repeated 20 times.

| Measure                                   | Result          |
|-------------------------------------------|-----------------|
| Rounds with exactly one winner            | 20 of 20        |
| Successful claims (`200`)                 | 20 of 2,000     |
| Refused claims (`409 claim-conflict`)     | 1,980 of 2,000  |
| Double claims                             | 0               |
| Peak database connections in use          | 100 in every round |
| Time to answer all 100 (median, worst)    | 2.46 s, 5.13 s  |

The times are for one laptop (Windows 11, Docker Desktop) with the requests sent in-process, so
they show that the database handles the contention, not how fast a deployed service would be. The
worst round was the first. The same guarantee through the real API, with latencies, is under
[the claim storm](#claim-storm-phase-9).

**Does the test catch a race?** The claim was temporarily replaced with a naive "read the status,
then write" version. In the first round all 100 volunteers were told they had the task, and the
test failed.

```powershell
uv run --directory backend pytest tests/integration/test_concurrent_claim.py -s
```

## Live update latency (Phase 3)

A report posted to the API is readable on a coordinator's dashboard, in a second browser, after
169 to 405 ms (three runs, local Docker, Edge, `tests/e2e/live-update.spec.ts`). The test fails above 2000 ms.

## AI pipeline (Phase 4)

330 labelled messages (English, Tanglish, Tamil, spam) scored with the fake provider and fake embedder:
needs F1 0.93, location 0.99, spam F1 1.00, urgency 0.91, critical recall 0.86, duplicate pair F1 0.77
(at the stricter cut-off for area-only reports, ADR-027; it was 0.64 at 0.85).
With the real multilingual embedding model instead of the fake one (fastembed, 330 messages, keyword
reader) duplicate pair F1 is 0.74 at the same cut-off: no better (ADR-034).
These show that the harness works and give CI something to guard; they are not a claim about a real
model. Method, charts and caveats are in [ai-eval.md](ai-eval.md).

A report posted to the API is readable on a coordinator's dashboard 429 ms later with the full AI
pipeline in between (`tests/e2e/live-update.spec.ts`, local Docker, Edge).

## Offline sync (2026-12-17, Phase 5)

`tests/e2e/offline.pwa.spec.ts`, against the built app and a local stack, in Edge imitating a
Pixel 7. A volunteer claims a task, loses the connection, makes three changes (two status changes
and a note with a photo), reloads the page, and reconnects.

| Measure                                        | Result |
|------------------------------------------------|--------|
| Changes made offline                           | 3      |
| Changes lost                                   | 0      |
| Changes applied twice                          | 0      |
| Sent anything before the connection returned   | no     |

The same batch sent twice at the same moment is applied once
(`tests/integration/test_sync.py`). A task reassigned while its volunteer is offline stays with its
new holder, and the volunteer is told.

## Test coverage (Phase 9)

`uv run pytest --cov=app --cov=worker --cov=ai` on the whole backend suite (790 tests; coverage figures from the run before the circuit breaker was added):

| Package | Statements | Covered | Target |
|---|---|---|---|
| `app/requests` | 524 | 99.4% | 85% |
| `app/sync` | 154 | 95.5% | 85% |
| `app/intake` | 249 | 97.6% | 85% |
| `worker` | 350 | 88.3% | 85% |
| `ai` | 1,234 | 97.5% | 85% |
| Everything (`app`, `worker`, `ai`) | 5,350 | 95.7% | none |

`ai` and `worker` were first measured at 82.2% and 88.3%: the evaluation tools (`ai/eval/report.py`
and `run_eval.py`) and the queue-depth exporter had no tests. They have now, and the replay
test that sometimes failed was made steadier (see [progress.md](progress.md#phase-9-proof-and-polish-2026-12-22)).
Real providers were not excluded from the figures. Their code is covered by tests that answer
through a stand-in HTTP transport; nothing here ran against the real services.

## Flood load (Phase 9)

The scenario in the plan: about 10,000 reports in 10 minutes, with a burst at three times the usual
rate for 2 of the 10 minutes (from minute 5.5 to 7.5). `loadtest/intake_spike.js`, run with k6 1.8.3
inside the stack's Docker network.

- **The mix:** half web form, a quarter signed SMS webhooks, a quarter signed WhatsApp webhooks, in
  English, Tanglish and Tamil script, with a different visitor address, phone number and
  idempotency key on every message. Two in every hundred are sent a second time with the same key,
  as a client that never saw the answer would.
- **The rate:** 12.5 a second normally, 37.5 a second in the 2-minute burst. The plan's "10,000"
  became 9,999 acknowledged, because k6 needs whole numbers for each stage's rate.
- **What counts as lost:** the API answered 202 (or 200 for a resend) and the database has no row
  for that idempotency key, or the row was processed and has no help request. After the run,
  `backend/scripts/loadtest_verify.py` waits for the queue to drain and looks up every
  acknowledged key.

| Measure | Result |
|---|---|
| Messages acknowledged | 9,999 |
| **Lost** (acknowledged, then missing) | **0** |
| Processed into help requests | 9,999 |
| Failed or dead-lettered | 0 |
| Resends of an accepted key (200 expected) | 200, all answered 200 |
| HTTP requests sent, and failed | 10,199, and 0 |
| Intake latency: median, p95, p99 | 14.7 ms, **24.3 ms**, 36.1 ms |
| Slowest request | 260.7 ms (the very first, on a cold process) |
| Peak rate accepted, and processed | 37.6 per second, and 41.8 per second |
| Peak queue depth (waiting plus in flight) | 138 |
| Time to drain after the last message | 0 s: the worker kept up with the burst |

![Messages per second, queue depth and intake latency over the 10 minutes](media/loadtest/baseline.svg)

The shaded band is the burst. The orange line (processed) lags the blue (accepted) by a few
seconds inside it and the queue peaks at 138, then both fall together.

## Failure injection (Phase 9)

The same scenario at half length (5,000 messages in 5 minutes, the same rates), with one fault
injected in the middle of the burst. The faults are scripts in `loadtest/chaos/`, in PowerShell and
bash. Each run starts from an empty database and a fresh stack. A client that gets a 5xx or no
answer tries again, up to five times, with the same key.

| Fault | Acknowledged | Lost | Duplicated | Redelivered | Retried by client | p95 intake | Peak queue | Everything processed |
|---|---|---|---|---|---|---|---|---|
| Worker stopped for 65 s (graceful) | 4,999 | **0** | **0** | 0 | 0 | 23.7 ms | 1,915 | 78 s after it came back |
| Worker killed (SIGKILL) mid-message | 4,999 | **0** | **0** | 9 | 0 | 21.0 ms | 558 | 334 s after the kill |
| Postgres restarted | 4,999 | **0** | **0** | 9 | 14 | 23.0 ms | 148 | 342 s after the restart |
| Queue stopped for 66 s (circuit breaker) | 4,999 | **0** | **0** | 0 | 0 | 29.3 ms | 455 | 341 s after it came back |

"Duplicated" cannot happen by construction (`help_requests.raw_message_id` is unique), so it is
checked, not assumed: every run found exactly one help request for each processed message.

What each run shows:

- **Worker stopped.** Reports kept being accepted at full speed while the queue grew to 1,915, and
  the worker cleared it in about 78 s once restarted. Processing keeps up with about 38 to 42 a
  second, so a burst at 37.5 a second leaves little spare capacity: this is where the autoscaling on
  queue depth (ADR-028) would earn its keep, and it was not part of these local runs.
- **Worker killed.** Nine messages were in flight and never acknowledged. They came back after the
  queue's 60 s visibility timeout, but their rows were still marked "processing", so the other
  copies were refused as busy. The sweeper frees a stuck row only after the 300 s processing
  timeout, and the sweeper's next pass puts it back on the queue. So the tail is about 5 to 6
  minutes. That is a choice (a shorter timeout recovers sooner but risks treating a slow worker as a
  dead one), not a defect, and it is the number to know.
- **Postgres restarted.** The database was away for about 2 seconds. 14 requests failed (no answer
  or a 5xx), and every one succeeded on the retry with its own key: none lost, none doubled. The
  slowest took 4.3 s with its retries. Nine messages were also redelivered and took the same slow
  route as in the killed-worker run (a busy row, freed by the sweeper after 5 minutes), which
  explains the same tail. I did not trace why it was nine in both runs.
- **Queue stopped.** Intake stayed up and answered 202 to every message, because the report is
  written to Postgres first. The queue is in memory and came back empty, so the sweeper had to put
  every waiting message back, in batches once a minute: the stepped pattern in the chart. Nothing was
  lost. The first version of this run had a flaw, described below, which a circuit breaker fixed.

![Worker stopped](media/loadtest/worker-stop.svg)

![Worker killed](media/loadtest/worker-kill.svg)

![Postgres restarted](media/loadtest/postgres-restart.svg)

![Queue stopped](media/loadtest/queue-stop.svg)

### A defect the chaos runs found

In the first full run, killing the worker and restarting Postgres each left **9 messages in the
dead-letter queue**, although every one of them was processed correctly in the end. The cause: a
copy of a message whose row was still "processing" was left on the queue, came back every 60 s,
and after five deliveries was moved to the dead-letter queue. In AWS that would have raised the
"dead-letter queue is not empty" alarm for nothing. The worker now deletes such a copy (the sweeper
recovers the row anyway), a test covers it (`test_a_second_copy_of_a_message_being_processed_...`),
and both scenarios were run again from scratch: the dead-letter queue stayed empty at 0, with the same
0 lost and the same recovery times. The other two scenarios and the baseline never had a busy copy
(0 redelivered) and were not repeated. The first run's figures are kept in
`loadtest/results/before-busy-fix.json`.

### A slow path the queue-stop run found

In the first run, intake answered 202 throughout the outage but each request first waited for its
2 s connection timeout to the queue, so every report took about 2 s and the p95 was **2,021 ms**.
Under real load that holds requests open until the server has none left. The API now has a circuit
breaker (`app/queue/breaker.py`, ADR-031): after 3 failed enqueues in a row it skips the enqueue for
10 s, then lets one trial through. A skipped report is already stored, so the sweeper enqueues it.

Same scenario, from a fresh stack, before and after:

| | Before | After |
|---|---|---|
| Intake p50, p95, p99 | 17.3, 2,021, 2,036 ms | 17.0, **29.3**, 56.0 ms |
| Slowest request | 2,258 ms | 2,042 ms (the first requests, before it opened) |
| Lost / failed / duplicated | 0 / 0 / 0 | 0 / 0 / 0 |
| Enqueue attempts that failed, and skipped | all of them waited | 41 tried, 1,883 skipped |
| Everything processed after the queue came back | 294 s | 341 s |

The last row is a little slower: reports that arrive in the 10 s after the queue returns, before the
breaker's trial, are left to the sweeper. One run of each, so a difference of that size may be
noise. Two earlier runs of the new code were thrown away because the laptop stalled partway
(the sampler that reads the queue every 2 s shows gaps of 148 s and 798 s), which made their drain times
meaningless; the figures above are from a run without a gap. The old figures are in
`loadtest/results/before-circuit-breaker.json`.

## Claim storm (Phase 9)

`loadtest/claim_storm.js`: 25 volunteers (the seeded accounts, signed in through the real login),
50 open tasks, and every volunteer tries every task: 1,250 claims, 50 in flight at a time. The result
is checked in SQL, not taken from the API's answers.

| Measure | Result |
|---|---|
| Claims that won (`200`) | 50: one for each task |
| Claims refused (`409`) | 1,200 |
| **Tasks won by more than one volunteer** | **0** |
| Tasks nobody won | 0 |
| Database disagrees with the winner the API named | 0 |
| Latency of all 1,275 requests (1,250 claims and 25 sign-ins): median, p95, max | 352 ms, 620 ms, 977 ms |

The latency is high because 50 requests are always waiting on one API process, about 70 requests a
second; no latency target was set for claims, so none is judged.

## Language model evaluation (Phase 9)

The plan asked for a real language model against the keyword baseline. Anthropic's API needs paid
credits that the account does not have, so the model used is **`llama3.1:8b` served by Ollama on this
laptop**, through the project's OpenAI-style provider pointed at `http://127.0.0.1:11434/v1`
(new settings `OPENAI_BASE_URL` and `LLM_TIMEOUT_SECONDS`). Nothing was sent off the machine and it
cost nothing. All 330 messages were scored, in about 3 hours of laptop time (median 25 s a message,
95th percentile 47 s). The embedder is the fake one in both columns. One message out of 330 failed
(the model's answer did not fit the schema twice) and counts as a miss.

| Score (330 messages) | Keyword rules | llama3.1:8b |
|---|---|---|
| Needs found (F1) | **0.929** | 0.773 |
| Vulnerable people (F1) | 0.938 | **0.942** |
| Spam (F1) | **1.000** | 0.959 |
| People count | **0.949** | 0.925 |
| Water level | **0.925** | 0.895 |
| Location | 0.993 | 0.993 |
| Urgency | **0.909** | 0.849 |
| Critical recall | 0.864 | **0.907** |
| Under-triage (said less urgent than it should be) | 9.5% | **5.4%** |
| Duplicates (pair F1, fake embedder) | **0.766** | 0.021 |
| Needs F1: English, Tamil, Tanglish | 0.90, 0.99, 0.91 | 0.88, 0.85, **0.60** |

What it shows, and what it does not:

- **The keyword rules win on most scores, the model wins on the one that matters most.** The model
  misses fewer critical cases (recall 0.91 against 0.86) and under-triages less (5.4% against
  9.5%), and is level on vulnerable people and location. It is behind on needs, urgency, spam and
  water level. Its weakest needs are `water` (precision 0.44, so it reports a water need
  that the labels do not) and `evacuation` (recall 0.58, so it misses many). I did not look into why.
- **Tanglish is where it falls apart:** needs F1 0.60 against 0.91 for the keywords. Tamil script scores 0.85 and English 0.88, so
  the Romanised mix is the hard case for this model.
- **The comparison is tilted towards the keywords.** They were written while looking at this
  dataset, so their numbers are the best they will look. The messages are also generated and cleaner
  than real ones.
- **The first run was nearly useless, and that was my request, not the model.** The schema sent to
  the model listed only three fields as required. Told only to fit the schema, the 8B model returned
  those three and left out every need, vulnerable person, water level and place (needs F1 0.04 on
  50 messages), even when its own evidence field quoted "need a boat". Listing every field as
  required (null is still allowed) fixed it. The change is in `ai/providers/openai.py` with a test,
  and the first run is kept in `backend/ai/eval/results/history/`. The Anthropic provider uses a
  tool call, a different mechanism, and was not run, so I cannot say whether it needs the same.
- **The duplicate score is not a model result.** With the fake embedder it compares the summaries
  each reader wrote, not a real embedding of the report, and the model's differently worded
  summaries never match (recall 0.01). The real embedder was run only with the keyword reader
  (F1 0.742 against 0.766, ADR-034). It was not run with the model's summaries, which is where a
  model of meaning could matter and would take about 3 more hours. `fastembed` is still not in the
  Docker image.
- **One 8B model, one run.** A bigger model, or Claude, may do much better, and the same model with a
  better prompt for Tanglish might too.

The result is `backend/ai/eval/results/openai_fake.json` and the rendered comparison, with charts,
is in [ai-eval.md](ai-eval.md). A run that is interrupted can be resumed with `--checkpoint`, which
saves each message as it finishes (the first full attempt died at message 175 and was lost before
that existed).

## The machine, and what it does not show

All load and chaos numbers: Windows 11 on an Intel Core i7-1360P laptop (16 threads), Docker Desktop
with 16 CPUs and 7.6 GiB, the load generator on the same machine as the system it loads (so they
compete for the CPU).

- **One API process and one worker process** (10 messages at a time), as docker compose runs them.
  The cloud runs several and scales workers by queue depth; this was not measured.
- **The fake AI provider and fake embedder.** The reading of each message takes almost no time, so
  the worker's speed here is the speed of everything except a language model. A real model would be
  slower and would need many more workers. This is the largest difference between these numbers and
  a real flood.
- **ElasticMQ** (in memory, one node) stands in for SQS, and a Postgres container for RDS. Their
  failure behaviour differs: SQS would not lose its queue the way a stopped ElasticMQ does.
- **Short runs.** 10 minutes, and 5 for the chaos scenarios, one run of each. These show the system
  is correct under these faults, not how it behaves over hours.
- **Not measured:** the deployed stack under load (the AWS run in
  [progress.md](progress.md) was one test report), autoscaling, WebSocket fan-out to many
  coordinators during the spike, and the photo upload path.

Reproduce, with Docker, `uv` and the k6 image (`docker pull grafana/k6:1.8.3`) on the machine:

```powershell
python loadtest/run.py baseline
python loadtest/run.py worker-stop
python loadtest/run.py claim-storm
python loadtest/report.py
```

`python loadtest/run.py all` runs everything in about 55 minutes. It uses its own Compose project
(`reliefgrid-load`, other ports), so it does not touch a stack you already have. The raw k6 output
is large and is not committed; the summaries, queue samples and database checks are in
`loadtest/results/`.
