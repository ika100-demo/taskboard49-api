from datetime import date

import pytest

from scripts.outage_proxy import OutageProxy
from taskboard49_api.db.connection import Database, DatabaseUnavailable
from taskboard49_api.tasks.store import TaskStore


def test_new_database_lists_empty(database_url: str) -> None:
    assert TaskStore(Database(database_url)).list() == []


def test_add_distinct_ids_and_order(database_url: str) -> None:
    s = TaskStore(Database(database_url))
    a = s.add("a", date(2027, 1, 15))
    b = s.add("b", None)
    assert a.id and b.id and a.id != b.id
    assert s.list() == [a, b]
    assert b.due_date is None


def test_title_round_trips_as_given(database_url: str) -> None:
    s = TaskStore(Database(database_url))
    t = s.add("  padded title ", None)
    assert t.title == "  padded title "
    assert s.list()[0].title == "  padded title "


def test_outage_raises_and_leaves_no_row(database_url: str) -> None:
    with OutageProxy.for_url(database_url) as proxy:
        s = TaskStore(Database(proxy.url))
        assert s.list() == []
        proxy.cut()
        with pytest.raises(DatabaseUnavailable):
            s.add("lost", None)
        proxy.restore()
        assert s.list() == []
