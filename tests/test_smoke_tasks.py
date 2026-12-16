"""Smoke tests for spec 001 (AC-001.1, AC-001.3, AC-001.7), via the base URL only."""

from __future__ import annotations

import json
import urllib.request
import uuid

import pytest


def _request(url: str, data: dict[str, object] | None = None) -> tuple[int, object]:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"} if body else {}
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return response.status, json.load(response)


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_create_task(smoke_base_url: str) -> None:  # AC-001.1
    title = f"smoke-{uuid.uuid4()}"
    status, body = _request(smoke_base_url + "/tasks", {"title": title, "due_date": "2027-01-15"})
    assert status == 201
    assert isinstance(body, dict)
    assert body["title"] == title
    assert body["due_date"] == "2027-01-15"
    assert isinstance(body["id"], str) and body["id"]


@pytest.mark.smoke
def test_smoke_list_tasks(smoke_base_url: str) -> None:  # AC-001.3
    status, body = _request(smoke_base_url + "/tasks")
    assert status == 200
    assert isinstance(body, list)
    for item in body:
        assert {"id", "title", "due_date"} <= set(item)


@pytest.mark.smoke
def test_smoke_health_ok(smoke_base_url: str) -> None:  # AC-001.7
    status, body = _request(smoke_base_url + "/health")
    assert status == 200
    assert body == {"status": "ok"}
