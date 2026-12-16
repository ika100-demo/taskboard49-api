"""Read-only smoke test for AC-002.2: the task list through the base URL only."""

from __future__ import annotations

import json
import urllib.request

import pytest


@pytest.mark.smoke
def test_smoke_list_tasks_ac_002_2(smoke_base_url: str) -> None:  # AC-002.2
    with urllib.request.urlopen(smoke_base_url + "/tasks", timeout=10) as response:
        assert response.status == 200
        body = json.load(response)
    assert isinstance(body, list)
    for item in body:
        assert set(item) == {"id", "title", "due_date"}
        assert isinstance(item["id"], str) and isinstance(item["title"], str)
        assert item["due_date"] is None or isinstance(item["due_date"], str)
