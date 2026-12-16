"""HTTP endpoints for tasks."""

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends

from taskboard49_api.db.connection import Database, get_database
from taskboard49_api.tasks.schemas import Task, TaskCreate
from taskboard49_api.tasks.store import TaskStore

logger = structlog.get_logger(__name__)


def get_task_store(db: Annotated[Database, Depends(get_database)]) -> TaskStore:
    return TaskStore(db)


router = APIRouter(tags=["tasks"])


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(
    body: TaskCreate,
    store: Annotated[TaskStore, Depends(get_task_store)],
) -> Task:
    task = store.add(body.title, body.due_date)
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(
    store: Annotated[TaskStore, Depends(get_task_store)],
) -> list[Task]:
    return store.list()
