"""Apply pending SQL migrations when the API starts."""

import hashlib
import re
from pathlib import Path

import psycopg

_MIGRATION_NAME = re.compile(r"^migration_(\d{4})\.sql$")


def run_migrations(database_url: str, directory: Path) -> None:
    print(f"[migrations] Checking migrations in {directory}", flush=True)
    migrations = []
    for path in directory.iterdir():
        match = _MIGRATION_NAME.fullmatch(path.name)
        if match:
            migrations.append((int(match.group(1)), path))
    migrations.sort(key=lambda item: item[0])

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "select pg_advisory_xact_lock(hashtextextended('companyagent.sql_migrations', 0))"
            )
            cursor.execute(
                """create table if not exists sql_migrations (
                    migration_number integer primary key,
                    filename text not null unique,
                    checksum text not null,
                    applied_at timestamptz not null default now()
                )"""
            )
            cursor.execute("select migration_number, filename, checksum from sql_migrations")
            applied = {row[0]: row[1:] for row in cursor.fetchall()}
            current = max(applied, default=0)
            latest = migrations[-1][0] if migrations else 0
            print(f"[migrations] Current: {current:04d}; available: {latest:04d}", flush=True)

            for number, path in migrations:
                checksum = hashlib.sha256(path.read_bytes()).hexdigest()
                previous = applied.get(number)
                if previous:
                    if previous != (path.name, checksum):
                        raise RuntimeError(f"migration {path.name} changed after being applied")
                    continue
                print(f"[migrations] Applying {path.name}", flush=True)
                cursor.execute(path.read_text(encoding="utf-8"))
                cursor.execute(
                    "insert into sql_migrations (migration_number, filename, checksum) values (%s, %s, %s)",
                    (number, path.name, checksum),
                )
                current = number
        connection.commit()
    print(f"[migrations] Up to date at: {current:04d}", flush=True)
