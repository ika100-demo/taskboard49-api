"""Forward-only schema migrations, serialised by an advisory lock."""

from __future__ import annotations

import psycopg
from psycopg.rows import TupleRow

LOCK_KEY = 491002

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE tasks (
        id         uuid        PRIMARY KEY,
        title      text        NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
        due_date   date        NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE INDEX tasks_created_at_id_idx ON tasks (created_at, id);
    """,
)


def migrate(conn: psycopg.Connection[TupleRow]) -> int:
    """Apply the missing migrations in the caller's transaction; return the schema version."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version int NOT NULL)")
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    current = int(row[0]) if row else 0
    for statement in MIGRATIONS[current:]:
        conn.execute(statement.encode())
    target = len(MIGRATIONS)
    if row is None:
        conn.execute("INSERT INTO schema_version (version) VALUES (%s)", (target,))
    elif current != target:
        conn.execute("UPDATE schema_version SET version = %s", (target,))
    return target
