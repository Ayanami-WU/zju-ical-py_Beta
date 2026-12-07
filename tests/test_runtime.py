import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import requests
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from server.runtime import PeerIdentity, PrivateLogger, tls_context
from server.settings import ROOT, Settings


class RuntimeSettingsTests(unittest.TestCase):
    def test_required_postgres_file_input_and_no_secret_repr(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            key = Fernet.generate_key()
            (root / "key").write_bytes(key)
            (root / "dsn").write_text("postgresql://user:private-password@database/service\n")
            env = {"ZJUICAL_KEY_FILE": str(root / "key"), "DATABASE_URL_FILE": str(root / "dsn")}
            with patch.dict(os.environ, env, clear=True):
                settings = Settings.from_env()
                self.assertIn("private-password", settings.database_url)
                self.assertNotIn("private-password", repr(settings))
                self.assertNotIn(key.decode(), repr(settings))
                self.assertEqual(settings.database_sslmode, "verify-full")
            with patch.dict(os.environ, {"ZJUICAL_KEY_FILE": str(root / "key")}, clear=True), self.assertRaises(ValueError):
                Settings.from_env()
            with patch.dict(os.environ, {**env, "DATABASE_URL": "other"}, clear=True), self.assertRaises(ValueError):
                Settings.from_env()

    def test_tls_partial_and_database_downgrade_fail_closed(self):
        base = dict(data_dir=Path("/unused"), public_url="https://calendar.example.test", encryption_key=Fernet.generate_key())
        for extra in [{"tls_cert_file": "cert"}, {"mtls_enabled": True},
                      {"mtls_enabled": True, "tls_cert_file": "c", "tls_key_file": "k", "tls_ca_file": "a"},
                      {"database_url": "postgresql://db/service", "database_sslmode": "disable"},
                      {"database_url": "postgresql://db/service", "database_cert_file": "c"}]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Settings(**base, **extra)

    def test_peer_cannot_be_spoofed_in_headers(self):
        application = Mock()
        status = Mock()
        result = PeerIdentity(application, "spiffe://test/peer")(
            {"HTTP_X_SSL_CLIENT_URI": "spiffe://test/peer"}, status)
        self.assertIn(b"Peer identity required", b"".join(result))
        self.assertEqual(status.call_args.args[0], "403 Forbidden")
        application.assert_not_called()

    def test_server_error_logs_do_not_contain_capability_or_exception(self):
        logger = object.__new__(PrivateLogger)
        logger.error_log = Mock()
        logger.error("/calendar/private-read-token.ics")
        logger.warning("secret header", "private-read-token")
        logger.exception("exception containing private-read-token")
        self.assertNotIn("private-read-token", str(logger.error_log.mock_calls))


def certificates(root):
    now = datetime.now(UTC)
    def make(name, ca=None, *, uri=None, server=False, common_name=None):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name or name)])
        builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(ca[1].subject if ca else subject)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(hours=1))
                   .add_extension(x509.BasicConstraints(ca=ca is None, path_length=None), critical=True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                   .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca[0].public_key() if ca else key.public_key()), critical=False)
                   .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
                                               key_encipherment=True, data_encipherment=False,
                                               key_agreement=False, key_cert_sign=ca is None,
                                               crl_sign=ca is None, encipher_only=None, decipher_only=None), critical=True))
        if ca:
            builder = builder.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH if server else ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        if server:
            builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        if uri:
            builder = builder.add_extension(x509.SubjectAlternativeName([x509.UniformResourceIdentifier(uri)]), critical=False)
        cert = builder.sign(ca[0] if ca else key, hashes.SHA256())
        (root / (name + ".pem")).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        path = root / (name + ".key")
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        path.chmod(0o600)
        return key, cert
    ca = make("ca")
    make("server", ca, server=True)
    make("peer", ca, uri="spiffe://test/peer")
    make("other", ca, uri="spiffe://test/other-workload")
    make("db-client", ca, uri="spiffe://test/database-client", common_name="postgres")
    foreign = make("foreign-ca")
    make("foreign", foreign, uri="spiffe://test/peer")


class NativeMTLSTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="zjuical-test-mtls-")
        cls.root = Path(cls.temp.name)
        certificates(cls.root)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.settings = Settings(cls.root, f"https://localhost:{cls.port}", Fernet.generate_key(), mtls_enabled=True,
                                tls_cert_file=str(cls.root / "server.pem"), tls_key_file=str(cls.root / "server.key"),
                                tls_ca_file=str(cls.root / "ca.pem"), peer_uri="spiffe://test/peer",
                                bind_host="127.0.0.1", bind_port=cls.port)
        # The fixture runs the actual production Gunicorn/TLS implementation.
        script = '''from pathlib import Path
import sys
from cryptography.fernet import Fernet
from server.runtime import Application
from server.settings import Settings
root=Path(sys.argv[1]);port=int(sys.argv[2])
settings=Settings(root,f"https://localhost:{port}",Fernet.generate_key(),mtls_enabled=True,tls_cert_file=str(root/'server.pem'),tls_key_file=str(root/'server.key'),tls_ca_file=str(root/'ca.pem'),peer_uri="spiffe://test/peer",bind_host="127.0.0.1",bind_port=port)
def app(environ,start):
 start("200 OK",[("Content-Type","text/plain")]);return [b"ok"]
Application(settings,app).run()
'''
        cls.process = subprocess.Popen([sys.executable, "-c", script, str(cls.root), str(cls.port)], cwd=ROOT,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", cls.port), timeout=.2):
                    return
            except OSError:
                if cls.process.poll() is not None:
                    raise AssertionError("TLS fixture failed to start") from None
                time.sleep(.1)
        cls.process.terminate()
        raise AssertionError("TLS fixture did not start")

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        _, error = cls.process.communicate(timeout=10)
        cls.temp.cleanup()
        if b"private-read-token" in error:
            raise AssertionError("TLS runtime logged a private URL")

    def request(self, name=None, **kwargs):
        client = requests.Session()
        client.trust_env = False
        with client:
            return client.get(f"https://localhost:{self.port}/calendar/private-read-token.ics",
                              cert=(str(self.root / (name + ".pem")), str(self.root / (name + ".key"))) if name else None,
                              verify=str(self.root / "ca.pem"), timeout=3, **kwargs)

    def test_correct_peer_is_accepted(self):
        self.assertEqual(self.request("peer").status_code, 200)

    def test_absent_or_untrusted_certificates_are_rejected(self):
        for name in [None, "foreign"]:
            with self.subTest(name=name), self.assertRaises(requests.exceptions.SSLError):
                self.request(name)

    def test_other_workload_from_same_ca_is_rejected(self):
        self.assertEqual(self.request("other", headers={"X-SSL-Client-URI": "spiffe://test/peer"}).status_code, 403)

    def test_minimum_tls_and_required_client_verification(self):
        context = tls_context(self.settings)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
