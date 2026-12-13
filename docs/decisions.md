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
