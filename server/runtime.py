"""Native TLS listener with exact Axiops Peer URI authorization."""

import hmac
import ssl

from gunicorn.app.base import BaseApplication
from gunicorn.glogging import Logger


def tls_context(settings):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cafile=settings.tls_ca_file)
    context.load_cert_chain(settings.tls_cert_file, settings.tls_key_file)
    return context


class PeerIdentity:
    def __init__(self, app, expected_uri):
        self.app, self.expected_uri = app, expected_uri

    def __call__(self, environ, start_response):
        # Gunicorn supplies this object, independently of all HTTP headers.
        connection = environ.get("gunicorn.socket")
        accepted = False
        if isinstance(connection, ssl.SSLSocket):
            certificate = connection.getpeercert()
            accepted = any(kind == "URI" and hmac.compare_digest(value.encode(), self.expected_uri.encode())
                           for kind, value in certificate.get("subjectAltName", ()))
        if not accepted:
            start_response("403 Forbidden", [("Content-Type", "text/plain"), ("Cache-Control", "no-store")])
            return [b"Peer identity required\n"]
        return self.app(environ, start_response)


class PrivateLogger(Logger):
    """Parser/TLS errors must not log capability URLs, headers or tracebacks."""
    def access(self, *args, **kwargs):
        pass

    def exception(self, *args, **kwargs):
        super().error("HTTP server exception (details suppressed)")

    def error(self, *args, **kwargs):
        super().error("HTTP server error (details suppressed)")

    def warning(self, *args, **kwargs):
        super().warning("HTTP server warning (details suppressed)")


class Application(BaseApplication):
    def __init__(self, settings, application):
        self.settings, self.application = settings, application
        # Validate certificate/key/CA before opening a listener; no HTTP downgrade.
        if settings.mtls_enabled:
            tls_context(settings)
            self.application = PeerIdentity(application, settings.peer_uri)
        super().__init__()

    def load_config(self):
        settings = self.settings
        host = f"[{settings.bind_host}]" if ":" in settings.bind_host and not settings.bind_host.startswith("[") else settings.bind_host
        config = {"bind": f"{host}:{settings.bind_port}", "workers": 1,
                  "worker_class": "gthread", "threads": 4, "timeout": 60,
                  "graceful_timeout": 45, "accesslog": None, "errorlog": "-",
                  "logger_class": PrivateLogger, "forwarded_allow_ips": "",
                  "limit_request_line": 8190, "limit_request_fields": 100,
                  "worker_tmp_dir": "/tmp"}
        if settings.mtls_enabled:
            config.update(certfile=settings.tls_cert_file, keyfile=settings.tls_key_file,
                          ca_certs=settings.tls_ca_file, cert_reqs=ssl.CERT_REQUIRED,
                          ssl_context=lambda conf, default_factory: tls_context(settings))
        for name, value in config.items():
            self.cfg.set(name, value)

    def load(self):
        from server.telemetry import tracer
        tracer("web")  # Initialize exporters after Gunicorn forks, not in the master.
        return self.application
