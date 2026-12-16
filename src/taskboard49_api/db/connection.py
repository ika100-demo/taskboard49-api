"""Postgres access: one short-lived connection per operation, no retries."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager

import psycopg
import structlog
from psycopg.rows import TupleRow

from .migrations import migrate

logger = structlog.get_logger(__name__)

_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="db-ping")
_databases: dict[str | None, Database] = {}
_databases_lock = threading.Lock()


class DatabaseUnavailable(Exception):  # noqa: N818 (name fixed by design.md)
    """The database cannot be reached or did not answer in time."""


class Database:
    def __init__(self, url: str | None) -> None:
        self._url = url
        self._schema_ready = False
        self._schema_lock = threading.Lock()
        self._missing_logged = False

    @contextmanager
    def _raw(self) -> Iterator[psycopg.Connection[TupleRow]]:
        """Connection in a transaction that commits on exit; outages become DatabaseUnavailable."""
        if self._url is None:
            if not self._missing_logged:
                self._missing_logged = True
                logger.warning("database_url_missing")
            raise DatabaseUnavailable("DATABASE_URL is not set")
        try:
            conn = psycopg.connect(
                self._url, connect_timeout=2, options="-c statement_timeout=3000"
            )
            try:
                with conn.transaction():
                    yield conn
            finally:
                conn.close()
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            logger.warning("database_unavailable", error=type(exc).__name__)
            raise DatabaseUnavailable("database unavailable") from None

    def ensure_schema(self) -> None:
        """Run the migrations once per instance (flag set only after a successful commit)."""
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            with self._raw() as conn:
                migrate(conn)
            self._schema_ready = True

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection[TupleRow]]:
        """Yield a connection inside a transaction (commit on exit); no retry."""
        self.ensure_schema()
        with self._raw() as conn:
            yield conn

    def _check(self) -> None:
        self.ensure_schema()
        with self._raw() as conn:
            conn.execute("SELECT 1")

    def ping(self, timeout: float = 0.8) -> bool:
        """True when the schema is in place and SELECT 1 answers within `timeout` seconds."""
        future = _executor.submit(self._check)
        try:
            future.result(timeout)
        except (FutureTimeout, DatabaseUnavailable):
            return False
        return True


def get_database() -> Database:
    """One Database per current value of DATABASE_URL."""
    url = os.environ.get("DATABASE_URL")
    with _databases_lock:
        db = _databases.get(url)
        if db is None:
            db = _databases[url] = Database(url)
        return db
