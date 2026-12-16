"""Acceptance tests for spec 001 (create and list in-memory tasks)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def store() -> Iterator[Any]:
    from taskboard49_api.tasks.api import get_task_store  # noqa: I001
    from taskboard49_api.tasks.store import TaskStore

    from taskboard49_api.main import app

    s = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: s
    try:
        yield s
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def tclient(store: Any) -> TestClient:
    from taskboard49_api.main import app

    return TestClient(app)


def _locs(response: Any) -> list[list[Any]]:
    return [entry["loc"] for entry in response.json()["detail"]]


def test_create_task_returns_201_with_fields(tclient: TestClient) -> None:  # AC-001.1
    r = tclient.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-15"})
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"id", "title", "due_date"}
    assert isinstance(body["id"], str) and body["id"]
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2027-01-15"


def test_task_ids_are_unique(tclient: TestClient) -> None:  # AC-001.1
    ids = {tclient.post("/tasks", json={"title": "Same"}).json()["id"] for _ in range(5)}
    assert len(ids) == 5


def test_title_is_trimmed_and_extra_fields_ignored(tclient: TestClient) -> None:  # AC-001.1
    r = tclient.post("/tasks", json={"title": "  Buy milk  ", "extra": 1})
    assert r.status_code == 201
    assert r.json()["title"] == "Buy milk"
    assert "extra" not in r.json()
    assert tclient.get("/tasks").json()[0]["title"] == "Buy milk"


def test_title_of_200_chars_accepted(tclient: TestClient) -> None:  # AC-001.1
    assert tclient.post("/tasks", json={"title": "a" * 200}).status_code == 201


def test_due_date_missing_gives_null(tclient: TestClient) -> None:  # AC-001.2
    r = tclient.post("/tasks", json={"title": "Call Bob"})
    assert r.status_code == 201
    assert r.json()["due_date"] is None


def test_due_date_null_gives_null(tclient: TestClient) -> None:  # AC-001.2
    r = tclient.post("/tasks", json={"title": "Call Bob", "due_date": None})
    assert r.status_code == 201
    assert r.json()["due_date"] is None


def test_list_empty(tclient: TestClient) -> None:  # AC-001.3
    r = tclient.get("/tasks")
    assert r.status_code == 200
    assert r.json() == []


def test_list_returns_created_tasks_oldest_first(tclient: TestClient) -> None:  # AC-001.3
    created = [
        tclient.post("/tasks", json={"title": t, "due_date": d}).json()
        for t, d in [("first", "2027-01-15"), ("second", None), ("third", "2020-05-01")]
    ]
    r = tclient.get("/tasks")
    assert r.status_code == 200
    assert r.json() == created
    assert [t["title"] for t in r.json()] == ["first", "second", "third"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": 5},
        {"title": True},
        {"title": None},
        {"title": ""},
        {"title": "   \t "},
        {"title": "a" * 201},
        {"title": [" x"]},
    ],
)
def test_invalid_title_rejected(tclient: TestClient, body: dict[str, Any]) -> None:  # AC-001.4
    r = tclient.post("/tasks", json=body)
    assert r.status_code == 422
    assert ["body", "title"] in _locs(r)
    assert tclient.get("/tasks").json() == []


def test_title_over_200_after_trim_boundary(tclient: TestClient) -> None:  # AC-001.4
    r = tclient.post("/tasks", json={"title": "a" * 201 + "  "})
    assert r.status_code == 422
    assert ["body", "title"] in _locs(r)


@pytest.mark.parametrize(
    "due",
    [
        "2027-02-30",
        "15.01.2027",
        "2027-01-15T10:00:00Z",
        "2027-01-15T00:00:00",
        "not a date",
        "",
        20270115,
        True,
    ],
)
def test_invalid_due_date_rejected(tclient: TestClient, due: Any) -> None:  # AC-001.5
    r = tclient.post("/tasks", json={"title": "x", "due_date": due})
    assert r.status_code == 422
    assert ["body", "due_date"] in _locs(r)
    assert tclient.get("/tasks").json() == []


def test_past_due_date_accepted(tclient: TestClient) -> None:  # AC-001.5
    r = tclient.post("/tasks", json={"title": "x", "due_date": "1999-12-31"})
    assert r.status_code == 201
    assert r.json()["due_date"] == "1999-12-31"


def test_restart_empties_tasks(store: Any) -> None:  # AC-001.6
    from taskboard49_api.tasks.api import get_task_store  # noqa: I001
    from taskboard49_api.tasks.store import TaskStore

    from taskboard49_api.main import app

    c = TestClient(app)
    assert c.post("/tasks", json={"title": "persist?"}).status_code == 201
    assert len(c.get("/tasks").json()) == 1
    fresh = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: fresh
    assert c.get("/tasks").json() == []


def test_health_still_ok(client: TestClient) -> None:  # AC-001.7
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
