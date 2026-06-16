"""
Prometheus metrics (Instructions section 22, Phase 18).

A dedicated registry (not the global default) so importing this module twice or
building the app repeatedly in tests never raises a duplicate-timeseries error.
Labels are deliberately low-cardinality (method, route template, status, type) —
never raw user_id / thread_id / memory_id.
"""

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)

REGISTRY = CollectorRegistry()

# --- HTTP ------------------------------------------------------------------
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"],
    registry=REGISTRY,
)
http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration",
    ["method", "path"],
    registry=REGISTRY,
)

# --- Agent / memory --------------------------------------------------------
agent_runs_total = Counter("agent_runs_total", "Conversation graph runs", registry=REGISTRY)
memory_reads_total = Counter("memory_reads_total", "Long-term memory reads", registry=REGISTRY)
memory_writes_total = Counter(
    "memory_writes_total", "Long-term memory writes", ["action"], registry=REGISTRY
)
memory_write_rejections_total = Counter(
    "memory_write_rejections_total",
    "Rejected memory writes (dup/invalid)",
    registry=REGISTRY,
)
degraded_mode_total = Counter(
    "degraded_mode_total", "Turns that ran in degraded mode", registry=REGISTRY
)

# --- Providers / tools -----------------------------------------------------
llm_requests_total = Counter("llm_requests_total", "Chat model requests", registry=REGISTRY)
embedding_requests_total = Counter(
    "embedding_requests_total", "Embedding requests", registry=REGISTRY
)
tool_executions_total = Counter(
    "tool_executions_total", "Tool executions", ["tool", "status"], registry=REGISTRY
)


def render_metrics() -> tuple[bytes, str]:
    """Return the exposition payload and its content type for /metrics."""
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
