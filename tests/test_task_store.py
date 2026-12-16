from datetime import date

from taskboard49_api.tasks.store import TaskStore


def test_new_store_is_empty() -> None:
    assert TaskStore().list() == []


def test_add_distinct_ids_and_order() -> None:
    s = TaskStore()
    a = s.add("a", date(2027, 1, 15))
    b = s.add("b", None)
    assert a.id and b.id and a.id != b.id
    assert s.list() == [a, b]
    assert b.due_date is None


def test_list_returns_copy() -> None:
    s = TaskStore()
    s.add("a", None)
    s.list().clear()
    assert len(s.list()) == 1
