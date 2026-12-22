# Measured results

Only numbers that were actually measured go here, with how to reproduce them.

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
worst round was the first. Load tests with real latency figures belong to a later phase.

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
