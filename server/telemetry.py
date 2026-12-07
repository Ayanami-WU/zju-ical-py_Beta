"""Opt-in OTLP traces; never automatically capture URLs, headers, SQL or bodies."""

import atexit
import contextlib
import os
import threading

from flask import g, request

_providers = {}
_lock = threading.Lock()


def tracer(role="web"):
    if os.environ.get("OTEL_SDK_DISABLED", "false").lower() == "true" or not (
        os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    ):
        return None
    identity = (os.getpid(), role)
    with _lock:
        if identity not in _providers:
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor
            protocol = os.environ.get("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", os.environ.get("OTEL_EXPORTER_OTLP_PROTOCOL", "http/protobuf"))
            if protocol == "grpc":
                from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            elif protocol == "http/protobuf":
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            else:
                raise ValueError("OTLP protocol must be grpc or http/protobuf")
            provider = TracerProvider(resource=Resource.create({
                "service.name": os.environ.get("OTEL_SERVICE_NAME", "zjuical-" + role), "service.component": role,
            }))
            # Exporters consume standard OTEL_* endpoint, header and certificate variables.
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(), max_queue_size=512, max_export_batch_size=128))
            _providers[identity] = provider
            atexit.register(provider.shutdown)
        return _providers[identity].get_tracer("zjuical")


@contextlib.contextmanager
def operation(name):
    active = tracer("worker")
    if active is None:
        yield
        return
    # No automatic exception events: driver/request exceptions can contain secrets.
    with active.start_as_current_span(name, record_exception=False, set_status_on_exception=False) as span:
        try:
            yield
        except Exception:
            from opentelemetry.trace import StatusCode
            span.set_status(StatusCode.ERROR)
            raise


def begin_request():
    active = tracer()
    if active is None:
        return
    route = request.url_rule.rule if request.url_rule else "unmatched"
    g.trace_span = active.start_span(request.method + " " + route, attributes={
        "http.request.method": request.method, "http.route": route,
    })


def end_request(response):
    span = getattr(g, "trace_span", None)
    if span:
        span.set_attribute("http.response.status_code", response.status_code)
        span.end()
        g.trace_span = None
    return response
