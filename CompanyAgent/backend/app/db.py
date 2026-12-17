from contextlib import contextmanager
from collections.abc import Iterator
from uuid import UUID

import psycopg
from .config import settings


def admin_connection() -> psycopg.Connection:
    # Management/authentication queries intentionally run outside application RLS.
    return psycopg.connect(settings.database_url)


@contextmanager
def connection(user_id: UUID) -> Iterator[psycopg.Connection]:
    # The RLS claim and every query must use the same transaction.
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("select set_config('app.user_id', %s, true)", (str(user_id),))
        yield conn
