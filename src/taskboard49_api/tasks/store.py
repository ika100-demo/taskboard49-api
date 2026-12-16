"""Postgres task store."""

import uuid
from datetime import date

from taskboard49_api.db.connection import Database
from taskboard49_api.tasks.schemas import Task


class TaskStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, title: str, due_date: date | None) -> Task:
        with self._db.connect() as conn:
            row = conn.execute(
                "INSERT INTO tasks (id, title, due_date) VALUES (%s, %s, %s) "
                "RETURNING id, title, due_date",
                (uuid.uuid4(), title, due_date),
            ).fetchone()
        if row is None:  # INSERT ... RETURNING always yields a row
            raise RuntimeError("insert returned no row")
        return Task(id=str(row[0]), title=row[1], due_date=row[2])

    def list(self) -> list[Task]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT id, title, due_date FROM tasks ORDER BY created_at, id"
            ).fetchall()
        return [Task(id=str(r[0]), title=r[1], due_date=r[2]) for r in rows]
