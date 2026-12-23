"""Traces da aplicação, exportados por OTLP/HTTP para o OpenTelemetry Collector.

A aplicação decide o que capturar (config.CAPTURE_CONTENT); o Collector redige CPF e salário do que passar.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import config


def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("assistant")


@contextmanager
def span(name: str, **options) -> Iterator[trace.Span]:
    """Um span por etapa. A mensagem de uma exceção pode trazer conteúdo, então só o tipo dela é registrado."""
    with tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False,
                                      **options) as current:
        try:
            yield current
        except Exception as exc:
            current.set_attribute("error.type", type(exc).__name__)
            current.set_status(trace.StatusCode.ERROR)
            raise


def capture(current: trace.Span, name: str, content: str) -> None:
    """Registra conteúdo (pergunta, resposta) somente quando o ambiente permite."""
    if config.CAPTURE_CONTENT:
        current.set_attribute(name, content)


def capture_messages(current: trace.Span, name: str, messages: list[dict]) -> None:
    capture(current, name, json.dumps(
        [{"role": m["role"], "parts": [{"type": "text", "content": m["content"]}]} for m in messages],
        ensure_ascii=False))
