"""Request and response models for tasks."""

import re
from datetime import date
from typing import Annotated

from pydantic import BaseModel, StringConstraints, field_validator

TitleStr = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200),
]

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class TaskCreate(BaseModel):
    title: TitleStr
    due_date: date | None = None

    @field_validator("due_date", mode="before")
    @classmethod
    def _parse_due_date(cls, v: object) -> date | None:
        if v is None:
            return None
        if not isinstance(v, str) or not _DATE_RE.fullmatch(v):
            raise ValueError("due_date must be a YYYY-MM-DD calendar date")
        return date.fromisoformat(v)


class Task(BaseModel):
    id: str
    title: str
    due_date: date | None
