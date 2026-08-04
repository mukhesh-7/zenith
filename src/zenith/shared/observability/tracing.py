"""OpenTelemetry tracing."""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_OFF, ParentBased, TraceIdRatioBased

from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


def configure_tracing(
    *,
    enabled: bool,
    endpoint: str | None,
    service_name: str,
    service_version: str,
    instance: str,
    environment: str,
    sample_ratio: float = 1.0,
) -> None:
    """A provider is installed even when disabled, sampling nothing, so call sites need
    no `if tracing_enabled` branches."""
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": service_version,
            "service.instance.id": instance,
            "deployment.environment": environment,
        }
    )

    sampler = ParentBased(TraceIdRatioBased(sample_ratio)) if enabled else ALWAYS_OFF
    provider = TracerProvider(resource=resource, sampler=sampler)

    if enabled and endpoint:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True))
        )
        _log.info("tracing.enabled", endpoint=endpoint, sample_ratio=sample_ratio)

    trace.set_tracer_provider(provider)


def get_tracer(name: str) -> trace.Tracer:
    return trace.get_tracer(name)


def shutdown_tracing() -> None:
    provider = trace.get_tracer_provider()
    if isinstance(provider, TracerProvider):
        provider.shutdown()
