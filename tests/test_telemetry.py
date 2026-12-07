import atexit
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from server import telemetry
from server.app import create_app
from server.settings import Settings


class TelemetryTests(unittest.TestCase):
    def tearDown(self):
        for provider in telemetry._providers.values():
            atexit.unregister(provider.shutdown)
            provider.shutdown()
        telemetry._providers.clear()

    def test_opt_in_and_disabled_do_not_create_exporters(self):
        for env in [{}, {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318", "OTEL_SDK_DISABLED": "true"}]:
            with patch.dict(os.environ, env, clear=True):
                self.assertIsNone(telemetry.tracer())
                self.assertFalse(telemetry._providers)

    def test_routes_are_templates_and_exceptions_do_not_export_secrets(self):
        exporter = InMemorySpanExporter()
        env = {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318", "OTEL_SERVICE_NAME": "test-service",
               "OTEL_RESOURCE_ATTRIBUTES": "deployment.environment.name=qa"}
        with patch.dict(os.environ, env, clear=True), patch(
            "opentelemetry.exporter.otlp.proto.http.trace_exporter.OTLPSpanExporter", return_value=exporter
        ), tempfile.TemporaryDirectory() as folder:
            app = create_app(Settings(Path(folder), "https://calendar.example.test", Fernet.generate_key()))
            client = app.test_client()
            client.get("/calendar/" + "x" * 43 + ".ics?private-query=value", base_url="https://calendar.example.test",
                       headers={"Cookie": "private-cookie=value"})
            with self.assertRaises(ValueError):
                with telemetry.operation("school.sync"):
                    raise ValueError("private-school-response")
            for provider in telemetry._providers.values():
                provider.force_flush()
            spans = exporter.get_finished_spans()
            self.assertEqual(len(spans), 2)
            http = next(span for span in spans if span.name.startswith("GET"))
            self.assertEqual(http.attributes["http.route"], "/calendar/<token>.ics")
            self.assertEqual(http.attributes["http.response.status_code"], 404)
            self.assertEqual(http.resource.attributes["service.name"], "test-service")
            text = "\n".join(span.to_json() for span in spans)
            for private in ["x" * 43, "private-query", "private-cookie", "private-school-response"]:
                self.assertNotIn(private, text)

    def test_standard_grpc_protocol_and_invalid_protocol(self):
        exporter = InMemorySpanExporter()
        with patch.dict(os.environ, {"OTEL_EXPORTER_OTLP_ENDPOINT": "https://collector:4317", "OTEL_EXPORTER_OTLP_PROTOCOL": "grpc"}, clear=True), patch(
            "opentelemetry.exporter.otlp.proto.grpc.trace_exporter.OTLPSpanExporter", return_value=exporter
        ) as constructor:
            self.assertIsNotNone(telemetry.tracer())
            constructor.assert_called_once_with()
        with patch.dict(os.environ, {"OTEL_EXPORTER_OTLP_ENDPOINT": "https://collector", "OTEL_EXPORTER_OTLP_PROTOCOL": "unknown"}, clear=True):
            with self.assertRaises(ValueError):
                telemetry.tracer("invalid-protocol")
