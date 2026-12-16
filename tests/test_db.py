"""Unit tests for the db package (migrations, outage handling)."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from scripts.outage_proxy import OutageProxy
from taskboard49_api.db import Database, DatabaseUnavailable
from taskboard49_api.db.migrations import MIGRATIONS, migrate


def test_migrate_is_idempotent(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        assert migrate(conn) == len(MIGRATIONS)
        conn.commit()
        assert migrate(conn) == len(MIGRATIONS)
        conn.commit()
        rows = conn.execute("SELECT version FROM schema_version").fetchall()
    assert rows == [(len(MIGRATIONS),)]


def test_concurrent_migrations_both_succeed(database_url: str) -> None:
    def run() -> int:
        with psycopg.connect(database_url) as conn:
            version = migrate(conn)
            conn.commit()
            return version

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run), pool.submit(run)]
        results = [f.result() for f in futures]
    assert results == [len(MIGRATIONS)] * 2


def test_cut_proxy_gives_unavailable_and_fast_ping(database_url: str) -> None:
    with OutageProxy.for_url(database_url) as proxy:
        db = Database(proxy.url)
        assert db.ping() is True
        proxy.cut()
        started = time.monotonic()
        assert db.ping() is False
        assert time.monotonic() - started < 1
        with pytest.raises(DatabaseUnavailable), db.connect():
            pass
        proxy.restore()
        assert db.ping() is True


def test_missing_url_is_unavailable() -> None:
    db = Database(None)
    with pytest.raises(DatabaseUnavailable), db.connect():
        pass
    assert db.ping() is False
