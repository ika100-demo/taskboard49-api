"""Acceptance tests for spec 002 (store tasks in Postgres), against a real Postgres.

Fixtures `database_url` (autouse) and the helpers in `tests/postgres_harness.py` come from the
test seam in docs/specs/002-store-tasks-in-postgres/design.md.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from scripts.outage_proxy import OutageProxy

UNAVAILABLE = {"detail": "database unavailable"}


def _service(url: str) -> Any:
    from tests.postgres_harness import ServiceProcess

    return ServiceProcess(url)


@pytest.fixture()
def tclient() -> TestClient:
    from taskboard49_api.main import app

    return TestClient(app)


@pytest.fixture()
def proxy(database_url: str) -> Iterator[OutageProxy]:
    with OutageProxy.for_url(database_url) as p:
        yield p


@pytest.fixture()
def outage_client(proxy: OutageProxy) -> Iterator[TestClient]:
    """In-process app whose database is reached through the cuttable proxy."""
    from taskboard49_api.db import Database, get_database

    from taskboard49_api.main import app

    db = Database(proxy.url)
    app.dependency_overrides[get_database] = lambda: db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _count_rows(url: str) -> int:
    with psycopg.connect(url, autocommit=True) as conn:
        exists = conn.execute("SELECT to_regclass('public.tasks') IS NOT NULL").fetchone()
        assert exists is not None and exists[0], "tasks table missing: service did not create it"
        row = conn.execute("SELECT count(*) FROM tasks").fetchone()
    assert row is not None
    return int(row[0])


# --- AC-002.1 ---------------------------------------------------------------------------------


def test_tasks_survive_a_process_restart(database_url: str) -> None:  # AC-002.1
    created: list[dict[str, Any]] = []
    with _service(database_url) as first:
        for title, due in [("first", "2027-01-15"), ("second", None), ("third", "2020-05-01")]:
            r = httpx.post(first.base_url + "/tasks", json={"title": title, "due_date": due})
            assert r.status_code == 201
            created.append(r.json())
    with _service(database_url) as second:
        r = httpx.get(second.base_url + "/tasks")
    assert r.status_code == 200
    assert r.json() == created
    assert [t["title"] for t in r.json()] == ["first", "second", "third"]


# --- AC-002.2 ---------------------------------------------------------------------------------


def test_list_is_empty_without_tasks(  # AC-002.2
    tclient: TestClient, database_url: str
) -> None:
    r = tclient.get("/tasks")
    assert r.status_code == 200
    assert r.json() == []
    assert _count_rows(database_url) == 0  # the tasks table exists, created by the service


def test_list_returns_created_tasks_oldest_first(  # AC-002.2
    tclient: TestClient, database_url: str
) -> None:
    created = [
        tclient.post("/tasks", json={"title": t, "due_date": d}).json()
        for t, d in [("first", "2027-01-15"), ("second", None), ("third", "2020-05-01")]
    ]
    r = tclient.get("/tasks")
    assert r.status_code == 200
    assert r.json() == created
    assert _count_rows(database_url) == 3  # stored in the database, not in the process


def test_list_orders_by_recorded_creation_time_then_id(  # AC-002.2
    tclient: TestClient, database_url: str
) -> None:
    assert tclient.get("/tasks").json() == []  # the service has created its schema
    rows = [
        ("00000000-0000-0000-0000-00000000000b", "late", "2030-01-01"),
        ("00000000-0000-0000-0000-00000000000a", "tie-a", None),
        ("00000000-0000-0000-0000-00000000000c", "tie-c", None),
        ("00000000-0000-0000-0000-00000000000d", "early", "2020-02-02"),
    ]
    stamps = [
        "2026-01-03 00:00:00+00",
        "2026-01-02 00:00:00+00",
        "2026-01-02 00:00:00+00",
        "2026-01-01 00:00:00+00",
    ]
    _count_rows(database_url)  # asserts the service created the tasks table
    with psycopg.connect(database_url, autocommit=True) as conn:
        for (id_, title, due), stamp in zip(rows, stamps, strict=True):
            conn.execute(
                "INSERT INTO tasks (id, title, due_date, created_at) VALUES (%s, %s, %s, %s)",
                (id_, title, due, stamp),
            )
    r = tclient.get("/tasks")
    assert r.status_code == 200
    assert r.json() == [
        {"id": rows[3][0], "title": "early", "due_date": "2020-02-02"},
        {"id": rows[1][0], "title": "tie-a", "due_date": None},
        {"id": rows[2][0], "title": "tie-c", "due_date": None},
        {"id": rows[0][0], "title": "late", "due_date": "2030-01-01"},
    ]


# --- AC-002.3 ---------------------------------------------------------------------------------


def test_service_creates_schema_on_an_empty_database(  # AC-002.3
    tclient: TestClient, database_url: str
) -> None:
    r = tclient.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready"}
    assert _count_rows(database_url) == 0


def test_two_instances_start_at_once_on_an_empty_database(database_url: str) -> None:  # AC-002.3
    with ExitStack() as stack:
        with ThreadPoolExecutor(max_workers=2) as pool:
            instances = list(
                pool.map(lambda _: stack.enter_context(_service(database_url)), range(2))
            )
        for instance in instances:
            r = httpx.get(instance.base_url + "/ready")
            assert r.status_code == 200
            assert r.json() == {"status": "ready"}
    assert _count_rows(database_url) == 0


# --- AC-002.4 ---------------------------------------------------------------------------------


def test_task_created_on_one_instance_is_listed_by_both(database_url: str) -> None:  # AC-002.4
    with _service(database_url) as a, _service(database_url) as b:
        for i, (writer, other) in enumerate([(a, b), (b, a), (a, b), (b, a)]):
            r = httpx.post(writer.base_url + "/tasks", json={"title": f"t{i}"})
            assert r.status_code == 201
            created = r.json()
            for instance in (writer, other):
                listed = httpx.get(instance.base_url + "/tasks")
                assert listed.status_code == 200
                assert created in listed.json()


# --- AC-002.5 ---------------------------------------------------------------------------------


def test_twenty_concurrent_posts_over_two_instances(database_url: str) -> None:  # AC-002.5
    with _service(database_url) as a, _service(database_url) as b:
        bases = [a.base_url, b.base_url]
        titles = [f"concurrent-{i}" for i in range(20)]

        def post(i: int) -> httpx.Response:
            return httpx.post(bases[i % 2] + "/tasks", json={"title": titles[i]}, timeout=20)

        with ThreadPoolExecutor(max_workers=20) as pool:
            responses = list(pool.map(post, range(20)))
        assert [r.status_code for r in responses] == [201] * 20
        ids = [r.json()["id"] for r in responses]
        assert len(set(ids)) == 20
        for base in bases:
            listed = httpx.get(base + "/tasks").json()
            assert sorted(t["title"] for t in listed) == sorted(titles)
            assert sorted(t["id"] for t in listed) == sorted(ids)


# --- AC-002.6 ---------------------------------------------------------------------------------


def test_database_down_gives_503_within_3_seconds(  # AC-002.6
    outage_client: TestClient, proxy: OutageProxy
) -> None:
    assert outage_client.get("/tasks").json() == []
    proxy.cut()
    started = time.monotonic()
    posted = outage_client.post("/tasks", json={"title": "lost", "due_date": "2027-01-15"})
    assert time.monotonic() - started < 3.0
    assert posted.status_code == 503
    assert posted.json() == UNAVAILABLE
    started = time.monotonic()
    listed = outage_client.get("/tasks")
    assert time.monotonic() - started < 3.0
    assert listed.status_code == 503
    assert listed.json() == UNAVAILABLE


def test_a_503_post_leaves_no_task_after_recovery(  # AC-002.6
    outage_client: TestClient, proxy: OutageProxy, database_url: str
) -> None:
    kept = outage_client.post("/tasks", json={"title": "kept"}).json()
    proxy.cut()
    assert outage_client.post("/tasks", json={"title": "lost"}).status_code == 503
    time.sleep(1)  # a queued or retried request would land once the database is back
    proxy.restore()
    listed = outage_client.get("/tasks")
    assert listed.status_code == 200
    assert listed.json() == [kept]
    assert _count_rows(database_url) == 1


# --- AC-002.7 ---------------------------------------------------------------------------------


def test_ready_503_while_health_200_then_recovers(  # AC-002.7
    outage_client: TestClient, proxy: OutageProxy
) -> None:
    assert outage_client.get("/ready").status_code == 200
    proxy.cut()
    started = time.monotonic()
    ready = outage_client.get("/ready")
    assert time.monotonic() - started < 1.0
    assert ready.status_code == 503
    assert outage_client.get("/health").status_code == 200
    assert outage_client.get("/health").json() == {"status": "ok"}

    proxy.restore()
    deadline = time.monotonic() + 30
    while outage_client.get("/ready").status_code != 200:
        assert time.monotonic() < deadline, "/ready did not recover within 30 seconds"
        time.sleep(0.5)
    created = outage_client.post("/tasks", json={"title": "after outage"})
    assert created.status_code == 201
    assert outage_client.get("/tasks").json() == [created.json()]


def test_service_process_recovers_without_restart(  # AC-002.7
    proxy: OutageProxy,
) -> None:
    with _service(proxy.url) as svc:
        assert httpx.get(svc.base_url + "/ready").status_code == 200
        proxy.cut()
        assert httpx.get(svc.base_url + "/ready").status_code == 503
        assert httpx.get(svc.base_url + "/health").status_code == 200
        proxy.restore()
        deadline = time.monotonic() + 30
        while httpx.get(svc.base_url + "/ready").status_code != 200:
            assert time.monotonic() < deadline, "/ready did not recover within 30 seconds"
            time.sleep(0.5)
        assert httpx.post(svc.base_url + "/tasks", json={"title": "back"}).status_code == 201
        assert [t["title"] for t in httpx.get(svc.base_url + "/tasks").json()] == ["back"]


# --- AC-002.8 ---------------------------------------------------------------------------------

_INVALID_TITLES = [
    ({}, "missing"),
    ({"title": 5}, "string_type"),
    ({"title": True}, "string_type"),
    ({"title": ""}, "string_too_short"),
    ({"title": "   \t "}, "string_too_short"),
    ({"title": "a" * 201}, "string_too_long"),
    ({"title": "a" * 201 + "  "}, "string_too_long"),
]


@pytest.mark.parametrize(("body", "error_type"), _INVALID_TITLES)
def test_invalid_title_gives_422_and_stores_nothing(  # AC-002.8
    tclient: TestClient, database_url: str, body: dict[str, Any], error_type: str
) -> None:
    r = tclient.post("/tasks", json=body)
    assert r.status_code == 422
    entries = [e for e in r.json()["detail"] if e["loc"][-1] == "title"]
    assert [e["type"] for e in entries] == [error_type]
    assert tclient.get("/tasks").json() == []
    assert _count_rows(database_url) == 0


@pytest.mark.parametrize(
    "due", ["2027-02-30", "15.01.2027", "2027-01-15T10:00:00Z", "not a date", "", 20270115]
)
def test_invalid_due_date_gives_422_and_stores_nothing(  # AC-002.8
    tclient: TestClient, database_url: str, due: Any
) -> None:
    r = tclient.post("/tasks", json={"title": "x", "due_date": due})
    assert r.status_code == 422
    assert any(e["loc"][-1] == "due_date" for e in r.json()["detail"])
    assert tclient.get("/tasks").json() == []
    assert _count_rows(database_url) == 0


def test_valid_requests_keep_the_spec_001_fields(  # AC-002.8
    tclient: TestClient, database_url: str
) -> None:
    title = f"  ok-{uuid.uuid4().hex}  "
    r = tclient.post("/tasks", json={"title": title, "due_date": "2027-01-15"})
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"id", "title", "due_date"}
    assert body["title"].startswith("ok-") and body["due_date"] == "2027-01-15"
    listed = tclient.get("/tasks")
    assert listed.status_code == 200
    assert listed.json() == [body]
    assert _count_rows(database_url) == 1
