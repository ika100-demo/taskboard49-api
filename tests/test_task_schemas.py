from datetime import date

import pytest
from pydantic import ValidationError

from taskboard49_api.tasks.schemas import TaskCreate


def test_valid_with_date() -> None:
    t = TaskCreate.model_validate({"title": "Buy milk", "due_date": "2027-01-15"})
    assert t.title == "Buy milk"
    assert t.due_date == date(2027, 1, 15)


def test_due_date_absent_or_null() -> None:
    assert TaskCreate.model_validate({"title": "a"}).due_date is None
    assert TaskCreate.model_validate({"title": "a", "due_date": None}).due_date is None


def test_title_stripped() -> None:
    assert TaskCreate.model_validate({"title": "  hi  "}).title == "hi"


def test_title_200_accepted_after_trim() -> None:
    assert len(TaskCreate.model_validate({"title": "x" * 200}).title) == 200
    assert len(TaskCreate.model_validate({"title": " " + "x" * 200 + " "}).title) == 200


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": 5},
        {"title": True},
        {"title": None},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
    ],
)
def test_bad_title_rejected(body: dict[str, object]) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate(body)
    assert exc.value.errors()[0]["loc"] == ("title",)


@pytest.mark.parametrize(
    "value",
    ["2027-02-30", "15.01.2027", "2027-01-15T10:00:00Z", "2027-01-15T00:00:00", 20270115],
)
def test_bad_due_date_rejected(value: object) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate({"title": "a", "due_date": value})
    assert exc.value.errors()[0]["loc"] == ("due_date",)
