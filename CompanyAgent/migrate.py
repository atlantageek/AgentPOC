#!/usr/bin/env python3
"""Apply unapplied SQL migrations in order.

Usage:
    DATABASE_URL=postgresql://... python migrate.py
    python migrate.py --database-url postgresql://...

Requires psycopg 3: pip install "psycopg[binary]"
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

try:
    import psycopg
except ImportError as exc:  # pragma: no cover
    raise SystemExit('psycopg is required: pip install "psycopg[binary]"') from exc

MIGRATION_NAME = re.compile(r"^migration_(\d{4})\.sql$")


CREATE_MIGRATIONS_TABLE = """
create table if not exists sql_migrations (
    migration_number integer primary key,
    filename text not null unique,
    checksum text not null,
    applied_at timestamptz not null default now()
)
"""


def discover(directory: Path) -> list[tuple[int, Path]]:
    migrations: list[tuple[int, Path]] = []
    for path in directory.iterdir():
        match = MIGRATION_NAME.fullmatch(path.name)
        if match:
            migrations.append((int(match.group(1)), path))
    migrations.sort(key=lambda item: item[0])

    numbers = [number for number, _ in migrations]
    if len(numbers) != len(set(numbers)):
        raise RuntimeError("duplicate migration numbers found")
    return migrations


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apply(database_url: str, directory: Path) -> int:
    migrations = discover(directory)
    if not migrations:
        print(f"No migrations found in {directory}")
        return 0

    with psycopg.connect(database_url) as connection:
        # Serialize runners. The lock is transaction-scoped and released after
        # all migrations have either committed or rolled back.
        with connection.cursor() as cursor:
            cursor.execute("select pg_advisory_xact_lock(hashtextextended('companyagent.sql_migrations', 0))")
            cursor.execute(CREATE_MIGRATIONS_TABLE)
            cursor.execute("select migration_number, filename, checksum from sql_migrations")
            applied = {row[0]: row[1:] for row in cursor.fetchall()}

            for number, path in migrations:
                digest = checksum(path)
                previous = applied.get(number)
                if previous:
                    old_filename, old_digest = previous
                    if old_filename != path.name or old_digest != digest:
                        raise RuntimeError(
                            f"migration {number:04d} changed after being applied "
                            f"({old_filename}, {old_digest[:12]}... != {path.name}, {digest[:12]}...)"
                        )
                    print(f"skip {path.name}")
                    continue

                print(f"apply {path.name}")
                sql = path.read_text(encoding="utf-8")
                cursor.execute(sql)
                cursor.execute(
                    "insert into sql_migrations (migration_number, filename, checksum) values (%s, %s, %s)",
                    (number, path.name, digest),
                )

        connection.commit()

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="PostgreSQL connection URL (defaults to DATABASE_URL)",
    )
    parser.add_argument(
        "--migrations-dir",
        type=Path,
        default=Path(__file__).parent / "migrations",
        help="directory containing migration_XXXX.sql files",
    )
    args = parser.parse_args()

    if not args.database_url:
        parser.error("--database-url or DATABASE_URL is required")
    if not args.migrations_dir.is_dir():
        parser.error(f"migration directory does not exist: {args.migrations_dir}")

    try:
        return apply(args.database_url, args.migrations_dir)
    except Exception as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
