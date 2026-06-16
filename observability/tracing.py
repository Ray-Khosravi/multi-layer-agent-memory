"""
OpenTelemetry tracing setup (Instructions section 22, Phase 18).

When disabled (the default), this is a no-op so local dev and tests need nothing.
When enabled, it instruments FastAPI and, if an OTLP exporter and endpoint are
available, ships spans there. Setup never crashes the app — tracing is best
effort and must not take down request handling.
"""

from typing import Any

from observability.logging import get_logger

_log = get_logger("tracing")


def setup_tracing(app: Any, *, enabled: bool, endpoint: str | None, service_name: str) -> None:
    if not enabled:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )

                provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
            except ImportError:
                _log.warning("otlp_exporter_unavailable", endpoint=endpoint)
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
    except Exception as exc:
        _log.warning("tracing_setup_failed", error=type(exc).__name__)
