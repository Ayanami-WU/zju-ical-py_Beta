import os
import unittest
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from server.database import connect
from server.settings import Settings

URL = os.environ.get("ZJUICAL_TEST_DATABASE_URL")
CERTS = os.environ.get("ZJUICAL_TEST_DATABASE_TLS_DIR")


@unittest.skipUnless(URL and CERTS, "disposable PostgreSQL TLS fixture not provided")
class PostgreSQLTLS(unittest.TestCase):
    def settings(self, *, client="db-client", ca="ca", host="localhost"):
        parameters = conninfo_to_dict(URL)
        parameters["host"] = host
        folder = Path(CERTS)
        return Settings(Path("/unused"), "https://calendar.example.test", Fernet.generate_key(),
                        database_url=make_conninfo(**parameters), database_ca_file=str(folder / (ca + ".pem")),
                        database_cert_file=str(folder / (client + ".pem")) if client else None,
                        database_key_file=str(folder / (client + ".key")) if client else None)

    def test_valid_database_identity_uses_tls(self):
        with connect(self.settings(), None) as db:
            self.assertTrue(db.execute("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()").fetchone()[0])

    def test_missing_client_certificate_is_rejected(self):
        with self.assertRaises(psycopg.OperationalError):
            with connect(self.settings(client=None), None):
                self.fail("Certificate-free connection was accepted")

    def test_wrong_ca_hostname_and_client_identity_are_rejected(self):
        for settings in [self.settings(ca="foreign-ca"), self.settings(host="127.0.0.1"), self.settings(client="other")]:
            with self.subTest(kind="invalid TLS identity"), self.assertRaises(psycopg.OperationalError):
                with connect(settings, None):
                    self.fail("Invalid TLS identity was accepted")
