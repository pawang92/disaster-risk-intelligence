"""Low-cardinality Prometheus metrics; question and document contents are excluded."""

try:
    from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
except ImportError:  # A source checkout can still run before optional ops extras are installed.
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"

    class _NoopMetric:
        def labels(self, **_labels):
            return self

        def inc(self, *_args, **_kwargs):
            pass

        def observe(self, *_args, **_kwargs):
            pass

    Counter = Histogram = lambda *_args, **_kwargs: _NoopMetric()
    generate_latest = lambda: b""

HTTP_REQUESTS = Counter("rag_http_requests_total", "RAG HTTP requests", ["route", "method", "status"])
HTTP_LATENCY = Histogram("rag_http_request_duration_seconds", "RAG request latency", ["route", "method"])
RETRIEVALS = Counter("rag_retrievals_total", "RAG retrieval calls", ["outcome"])
GENERATIONS = Counter("rag_generations_total", "LLM generations", ["provider", "outcome"])
INGESTIONS = Counter("rag_ingestions_total", "Document ingestion jobs", ["outcome"])


def metrics_payload() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
