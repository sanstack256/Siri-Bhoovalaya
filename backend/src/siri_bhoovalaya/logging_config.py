"""Structured JSON logging and OpenTelemetry tracing configuration."""

import logging
import sys
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
import structlog

from siri_bhoovalaya.config import get_settings

_CONFIGURED = False


def configure_observability() -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return

    settings = get_settings()

    # OpenTelemetry TracerProvider
    resource = Resource.create({"service.name": settings.otel_service_name})
    provider = TracerProvider(resource=resource)
    trace.set_tracer_provider(provider)

    # Structlog JSON formatting
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    _CONFIGURED = True


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    configure_observability()
    return structlog.get_logger(name)


def get_tracer(name: str) -> trace.Tracer:
    configure_observability()
    return trace.get_tracer(name)
