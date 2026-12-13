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

The diagram shows the target system. `docs/progress.md` says which parts exist today.
