"""PostgreSQL transactions; SQLite is available only to legacy tests/migration."""

import hashlib
import re
import sqlite3
from contextlib import contextmanager

import psycopg


class Record(dict):
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def records(cursor):
    names = [column.name for column in cursor.description] if cursor.description else []
    return lambda values: Record(zip(names, values, strict=True))


class Connection:
    def __init__(self, raw, postgres):
        self.raw, self.postgres = raw, postgres

    def execute(self, statement, parameters=()):
        # All SQL is static application SQL, never supplied by users.
        if self.postgres:
            statement = statement.replace("?", "%s")
        return self.raw.execute(statement, parameters)

    def executescript(self, schema):
        if not self.postgres:
            return self.raw.executescript(schema)
        schema = re.sub(r"\bBLOB\b", "BYTEA", schema)
        schema = re.sub(r"\bREAL\b", "DOUBLE PRECISION", schema)
        for statement in schema.split(";"):
            if statement.strip() and not statement.strip().startswith("PRAGMA"):
                self.raw.execute(statement)

    def begin_write(self, scope):
        if self.postgres:
            identity = int.from_bytes(hashlib.sha256(scope.encode()).digest()[:8], "big", signed=True)
            self.raw.execute("SELECT pg_advisory_xact_lock(%s)", (identity,))
        else:
            self.raw.execute("BEGIN IMMEDIATE")

    @property
    def for_update(self):
        return " FOR UPDATE" if self.postgres else ""

    @property
    def claim_lock(self):
        return " FOR UPDATE SKIP LOCKED" if self.postgres else ""


@contextmanager
def connect(settings, sqlite_path):
    if settings.database_url is not None:
        options = {"sslmode": settings.database_sslmode, "connect_timeout": 10,
                   "application_name": "zjuical", "row_factory": records,
                   "options": "-c statement_timeout=15000 -c lock_timeout=10000 -c idle_in_transaction_session_timeout=20000"}
        for key, value in (("sslrootcert", settings.database_ca_file), ("sslcert", settings.database_cert_file),
                           ("sslkey", settings.database_key_file)):
            if value:
                options[key] = value
        with psycopg.connect(settings.database_url, **options) as raw:
            yield Connection(raw, True)
    else:
        # Compatibility harness only: service startup requires PostgreSQL.
        raw = sqlite3.connect(sqlite_path, timeout=10)
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys=ON")
        try:
            with raw:
                yield Connection(raw, False)
        finally:
            raw.close()
