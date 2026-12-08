"""Run against a disposable DB only: ZJUICAL_TEST_DATABASE_URL + ALLOW_RESET=yes."""

import concurrent.futures
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet, InvalidToken
from icalendar import Calendar
from psycopg.conninfo import conninfo_to_dict

from server.app import create_app
from server.migrate import transfer
from server.settings import Settings
from server.store import Store
from tests.test_service import FORM, ORIGIN, calendar_text

URL = os.environ.get("ZJUICAL_TEST_DATABASE_URL")


@unittest.skipUnless(URL, "disposable PostgreSQL URL not provided")
class PostgreSQLTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("ZJUICAL_TEST_ALLOW_RESET") != "yes" or conninfo_to_dict(URL).get("dbname") != "zjuical_qa":
            raise RuntimeError("Refusing to reset a database not explicitly marked zjuical_qa")
        with psycopg.connect(URL, sslmode="disable") as db:
            db.execute("DROP TABLE IF EXISTS sessions,limits,calendar_sources,subscriptions,metadata CASCADE")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(Path(self.temp.name) / "not-created", ORIGIN, Fernet.generate_key(),
                                 database_url=URL, database_sslmode="disable", allow_insecure_database=True)
        self.store = Store(self.settings)

    def create(self):
        return self.store.create(FORM, {"config": "config.json", "export": "courses", "include_todos": False})

    def test_api_and_custom_sources_use_postgres_without_local_persistence(self):
        app = create_app(self.settings)
        client = app.test_client()
        csrf = client.get("/api/session", base_url=ORIGIN).json["csrf"]
        def post(path, data):
            nonlocal csrf
            r = client.post("/api/" + path, base_url=ORIGIN, json=data, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
            self.assertEqual(r.status_code // 100, 2, r.json)
            csrf = r.json.get("csrf", csrf)
            return r.json
        state = post("subscriptions", FORM)
        url = state["subscription"]["url"]
        self.store.finish(self.store.claim(), calendar=calendar_text("School"))
        state = post("sources", {"kind": "upload", "name": "Custom", "content": calendar_text("Custom")})
        source = state["subscription"]["sources"][0]
        before = Calendar.from_ical(client.get(url).data).walk("VEVENT")
        state = post("sources", {"kind": "upload", "id": source["id"], "name": "Custom", "content": calendar_text("Changed")})
        after = Calendar.from_ical(client.get(url).data).walk("VEVENT")
        self.assertEqual({str(e["UID"]) for e in before}, {str(e["UID"]) for e in after})
        self.assertEqual(state["subscription"]["url"], url)
        self.assertEqual(len(after), 2)
        self.assertFalse(self.settings.data_dir.exists())
        with self.store.connection() as db:
            row = db.execute("SELECT credentials,calendar FROM subscriptions").fetchone()
            self.assertNotIn(FORM["secret"].encode(), row["credentials"])
            self.assertNotIn(b"School", row["calendar"])
        post("sources/" + source["id"] + "/delete", {})
        self.assertEqual(len(Calendar.from_ical(client.get(url).data).walk("VEVENT")), 1)

    def test_multiple_workers_claim_each_job_once(self):
        for _ in range(12):
            self.create()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            jobs = [job for job in pool.map(lambda _: self.store.claim(), range(20)) if job]
        self.assertEqual(len(jobs), 12)
        self.assertEqual(len({job["id"] for job in jobs}), 12)
        for job in jobs:
            self.store.finish(job, calendar=calendar_text())
        self.assertIsNone(self.store.claim())

    def test_quota_and_rate_limit_are_atomic_across_connections(self):
        self.store = Store(replace(self.settings, max_subscriptions=2))
        def create(_):
            try:
                self.create()
                return True
            except ValueError:
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(create, range(10))), 2)
            accepted = list(pool.map(lambda _: self.store.limit("test", "shared-ip", 3, 60), range(20)))
            self.assertEqual(sum(accepted), 3)

    def test_stale_job_and_source_result_cannot_overwrite_replacement(self):
        owner, _ = self.create()
        job = self.store.claim()
        self.store.update(owner, {**FORM, "secret": "replacement"}, {"config": "config.json", "export": "courses", "include_todos": False})
        self.store.finish(job, calendar=calendar_text("Stale"))
        self.assertIsNone(self.store.get(owner)["calendar"])
        identity = self.store.save_source(owner, source_id=None, kind="url", name="Remote", url="https://public.example.test/one")
        job = self.store.claim_source()
        self.store.save_source(owner, source_id=identity, kind="url", name="Remote", url="https://public.example.test/two")
        self.store.finish_source(job, calendar=calendar_text("Stale"))
        self.assertIsNone(self.store.sources(owner)[0]["calendar"])
        self.store.delete(owner)
        self.assertFalse(self.store.sources(owner))

    def source(self):
        settings = replace(self.settings, database_url=None, data_dir=Path(self.temp.name) / "legacy")
        store = Store(settings)
        owner, key = store.create(FORM, {"config": "config.json", "export": "courses"})
        store.finish(store.claim(), calendar=calendar_text("Legacy"))
        store.save_source(owner, source_id=None, kind="upload", name="Extra", content=calendar_text("Extra"))
        store.new_session(owner)
        store.limit("test", "ip", 2, 60)
        return store, owner, key

    def test_migration_preserves_ciphertext_keys_sessions_and_merged_feed(self):
        source, owner, key = self.source()
        before = source.path.read_bytes()
        content = source.merged_calendar(source.get(owner))
        preview = transfer(self.settings, source.path)
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["counts"]["calendar_sources"], 1)
        result = transfer(self.settings, source.path, apply=True, writers_stopped=True)
        self.assertTrue(result["verified"])
        self.assertEqual(self.store.owner_for_key(key), owner)
        self.assertEqual(self.store.get(owner)["feed_secret"], source.get(owner)["feed_secret"])
        self.assertEqual(self.store.merged_calendar(self.store.get(owner)), content)
        self.assertEqual(source.path.read_bytes(), before)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 1)

    def test_migration_rejects_wrong_key_nonempty_target_and_missing_writer_fence(self):
        source, _, _ = self.source()
        with self.assertRaises(ValueError):
            transfer(self.settings, source.path, apply=True)
        with self.assertRaises(InvalidToken):
            transfer(replace(self.settings, encryption_key=Fernet.generate_key()), source.path)
        self.create()
        with self.assertRaisesRegex(ValueError, "非空"):
            transfer(self.settings, source.path, apply=True, writers_stopped=True)

    def test_failed_migration_rolls_back_all_business_rows(self):
        source, _, _ = self.source()
        with self.store.connection() as db:
            db.execute("ALTER TABLE subscriptions ADD COLUMN unexpected TEXT")
        with self.assertRaisesRegex(ValueError, "结构"):
            transfer(self.settings, source.path, apply=True, writers_stopped=True)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM subscriptions").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM calendar_sources").fetchone()[0], 0)

    def test_wrong_target_key_is_rejected_and_expired_limits_are_pruned(self):
        with self.assertRaises(ValueError):
            Store(replace(self.settings, encryption_key=Fernet.generate_key()))
        self.store.limit("test", "ip", 1, -1)
        self.store.prune_expired()
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM limits").fetchone()[0], 0)

    def test_migration_preview_rejects_target_key_and_schema_mismatch(self):
        source, _, _ = self.source()
        with self.store.connection() as db:
            db.execute("UPDATE metadata SET value=? WHERE key='encryption-check'", (
                Fernet(Fernet.generate_key()).encrypt(json.dumps("zjuical-service-v1").encode()),))
        with self.assertRaisesRegex(ValueError, "主密钥"):
            transfer(self.settings, source.path)
        with self.store.connection() as db:
            db.execute("UPDATE metadata SET value=? WHERE key='encryption-check'", (
                self.store.encrypt("zjuical-service-v1"),))
            db.execute("ALTER TABLE subscriptions ADD COLUMN unexpected TEXT")
        with self.assertRaisesRegex(ValueError, "结构"):
            transfer(self.settings, source.path)

    def test_migration_verification_uses_binary_order_independent_of_database_locale(self):
        settings = replace(self.settings, database_url=None, data_dir=Path(self.temp.name) / "mixed-identities")
        source = Store(settings)
        for owner in ["a", "A", "z", "Z", "_", "0"]:
            source.create(FORM, {"config": "config.json", "export": "courses"}, owner=owner)
        with source.connection() as db:
            original = [row[0] for row in db.execute("SELECT id FROM subscriptions ORDER BY id")]
        result = transfer(self.settings, source.path, apply=True, writers_stopped=True)
        self.assertTrue(result["verified"])
        with self.store.connection() as db:
            migrated = [row[0] for row in db.execute('SELECT id FROM subscriptions ORDER BY id COLLATE "C"')]
        self.assertEqual(original, migrated)
