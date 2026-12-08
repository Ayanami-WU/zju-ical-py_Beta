"""One-way, verified SQLite -> PostgreSQL transfer; never changes feed keys."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from cryptography.fernet import Fernet
from psycopg import sql

from server.database import connect
from server.settings import Settings
from server.store import Store

TABLES = ("subscriptions", "calendar_sources", "sessions", "limits", "metadata")
ORDER = {"subscriptions": "id", "calendar_sources": "id", "sessions": "hash", "limits": "key", "metadata": "key"}


def canonical(row):
    return {key: value.hex() if isinstance(value, bytes) else value for key, value in dict(row).items()}


def normalized(table, row):
    row = dict(row)
    if table in {"subscriptions", "calendar_sources"}:
        row.update(lease=None, lease_until=0.0)
    return row


def signature(rows):
    digest = hashlib.sha256()
    count = 0
    for row in rows:
        digest.update(json.dumps(canonical(row), sort_keys=True, separators=(",", ":")).encode())
        digest.update(b"\n")
        count += 1
    return count, digest.digest()


def transfer(settings, path, *, apply=False, writers_stopped=False):
    if settings.database_url is None:
        raise ValueError("迁移目标必须是 PostgreSQL")
    if apply and not writers_stopped:
        raise ValueError("写入前必须停止旧 Web/worker 和目标工作负载，并传入 --writers-stopped")
    source = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    try:
        source.execute("BEGIN")
        if source.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("源数据库完整性检查失败")
        cipher = Fernet(settings.encryption_key)
        marker = source.execute("SELECT value FROM metadata WHERE key='encryption-check'").fetchone()
        if not marker or json.loads(cipher.decrypt(marker[0])) != "zjuical-service-v1":
            raise ValueError("必须使用源数据库对应的原主密钥")
        descriptions = {table: [item[1] for item in source.execute(f'PRAGMA table_info("{table}")')] for table in TABLES}
        if not all(descriptions.values()):
            raise ValueError("源数据库缺少必需表")
        source_signatures = {
            table: signature(normalized(table, row) for row in source.execute(f'SELECT * FROM "{table}" ORDER BY "{ORDER[table]}" COLLATE BINARY'))
            for table in TABLES
        }
        if apply:
            Store(settings)  # Creates only schema and verifies the existing installation key.
        with connect(settings, None) as db:
            db.begin_write("zjuical:migration:v1")
            existing = {table: db.execute("SELECT to_regclass(?)", (table,)).fetchone()[0] for table in TABLES}
            if any(existing.values()) and not all(existing.values()):
                raise ValueError("目标数据库结构不完整")
            if all(existing.values()):
                if apply:
                    db.raw.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
                        sql.SQL(",").join(map(sql.Identifier, TABLES))))
                target_marker = db.execute("SELECT value FROM metadata WHERE key='encryption-check'").fetchone()
                if target_marker:
                    try:
                        if json.loads(cipher.decrypt(target_marker[0])) != "zjuical-service-v1":
                            raise ValueError
                    except Exception:
                        raise ValueError("目标数据库主密钥不匹配") from None
                for table in TABLES:
                    # A new Store has just one encryption-check marker, no user data.
                    where = " WHERE key<>'encryption-check'" if table == "metadata" else ""
                    if db.raw.execute(sql.SQL("SELECT count(*) FROM {}" + where).format(sql.Identifier(table))).fetchone()[0]:
                        raise ValueError("目标数据库非空；拒绝覆盖或合并")
                    target_columns = [column.name for column in db.raw.execute(sql.SQL("SELECT * FROM {} LIMIT 0").format(sql.Identifier(table))).description]
                    if target_columns != descriptions[table]:
                        raise ValueError("源和目标表结构不一致")
            if not apply:
                return {"dry_run": True, "source_integrity": "ok", "target_empty": True,
                        "counts": {t: s[0] for t, s in source_signatures.items()}}
            db.execute("DELETE FROM metadata")
            for table in TABLES:
                columns = descriptions[table]
                statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns)),
                    sql.SQL(",").join(sql.Placeholder() for _ in columns))
                cursor = db.raw.cursor()
                rows = source.execute(f'SELECT * FROM "{table}" ORDER BY "{ORDER[table]}" COLLATE BINARY')
                while batch := rows.fetchmany(100):
                    cursor.executemany(statement, [tuple(normalized(table, row)[column] for column in columns) for row in batch])
            for table in TABLES:
                # PostgreSQL's locale can reorder URL-safe IDs differently from
                # SQLite. Hash identical rows in the same byte order on both ends.
                rows = db.raw.execute(sql.SQL('SELECT * FROM {} ORDER BY {} COLLATE "C"').format(sql.Identifier(table), sql.Identifier(ORDER[table])))
                if signature(rows) != source_signatures[table]:
                    raise ValueError("迁移校验失败，事务已回滚")
        return {"migrated": True, "verified": True, "feed_and_management_keys_preserved": True,
                "counts": {t: s[0] for t, s in source_signatures.items()}}
    finally:
        source.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", required=True, type=Path)
    parser.add_argument("--apply", action="store_true", help="Default is a read-only dry run")
    parser.add_argument("--writers-stopped", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(transfer(Settings.from_env(), args.sqlite, apply=args.apply, writers_stopped=args.writers_stopped)))
    except Exception as error:
        # DB driver exceptions may contain connection details. Never print them.
        raise SystemExit(f"Migration failed: {type(error).__name__}; no credentials were logged") from None


if __name__ == "__main__":
    main()
