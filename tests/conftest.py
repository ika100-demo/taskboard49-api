"""Shared pytest fixtures."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from taskboard49_api.main import app
from tests.postgres_harness import create_database, drop_database, start_cluster


@pytest.fixture(scope="session")
def postgres_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Admin URL of a Postgres server: TEST_DATABASE_URL, else a throwaway devbox cluster."""
    external = os.environ.get("TEST_DATABASE_URL")
    if external:
        yield external
        return
    if shutil.which("initdb") is None or shutil.which("pg_ctl") is None:
        pytest.fail("initdb not found: run inside devbox (postgresql@16)", pytrace=False)
    # A short path: the unix socket path of the cluster has a small length limit.
    tmp: Path = tmp_path_factory.mktemp("pg")
    admin_url, stop = start_cluster(tmp)
    try:
        yield admin_url
    finally:
        stop()


@pytest.fixture(autouse=True)
def database_url(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[str | None]:
    """A fresh database per test, set as DATABASE_URL; None for smoke tests (no cluster)."""
    if request.node.get_closest_marker("smoke") is not None:
        yield None
        return
    admin_url: str = request.getfixturevalue("postgres_server")
    url = create_database(admin_url)
    monkeypatch.setenv("DATABASE_URL", url)
    try:
        yield url
    finally:
        drop_database(admin_url, url)


@pytest.fixture()
def client() -> TestClient:
    """A TestClient for the FastAPI application."""
    return TestClient(app)
