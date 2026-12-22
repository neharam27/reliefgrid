"""Prometheus metrics. Each process exposes the ones it changes."""

from prometheus_client import Counter, Gauge, Histogram

INTAKE_MESSAGES = Counter("intake_messages_total", "Messages accepted", ["channel"])
ENQUEUE_FAILURES = Counter("queue_enqueue_failures_total", "Stored messages that failed to enqueue")
ENQUEUE_SKIPPED = Counter(
    "queue_enqueue_skipped_total", "Stored messages not enqueued because the queue circuit is open"
)
WORKER_MESSAGES = Counter("worker_messages_total", "Queue messages handled", ["outcome"])
WORKER_SECONDS = Histogram("worker_processing_seconds", "Time to process one message")
SWEEPER_REQUEUED = Counter("sweeper_requeued_total", "Messages the sweeper put back on the queue")
CLAIMS = Counter("claims_total", "Claim attempts", ["result"])
WS_CONNECTIONS = Gauge("websocket_connections", "Open WebSocket connections")
# Set only by the queue exporter, which reads them from SQS.
QUEUE_MESSAGES = Gauge(
    "sqs_queue_messages", "Messages in a queue, as SQS reports them", ["queue", "state"]
)

HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests handled", ["method", "route", "status"]
)

HTTP_REQUEST_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 5),
)
