---
spec_id: 001-create-and-list-in-memory-tasks
shape: service-python
spec_hash: 6c76cb136765
summary: In-memory task resource with POST /tasks and GET /tasks, validated by Pydantic, standard 422 errors
tasks:
  - id: t1
    title: Add task schemas and in-memory TaskStore
    files: [src/taskboard49_api/tasks/__init__.py, src/taskboard49_api/tasks/schemas.py, src/taskboard49_api/tasks/store.py, tests/test_task_schemas.py, tests/test_task_store.py]
    covers: [AC-001.1, AC-001.2, AC-001.4, AC-001.5, AC-001.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Expose POST /tasks and GET /tasks and mount the router
    files: [src/taskboard49_api/tasks/api.py, src/taskboard49_api/main.py]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
human_steps:
  - Confirm that the taskboard49-api entry in ika100-demo/taskboard49-gitops system.yaml runs exactly one replica (and no autoscaler) while tasks are held in memory (spec assumption A7)
---

# Plan — 001 Create and list in-memory tasks

The design is in [design.md](design.md). That file holds the binding contract and the test seam: `app.dependency_overrides[get_task_store]`.

## t1 — Add task schemas and in-memory TaskStore

**Files:** src/taskboard49_api/tasks/__init__.py, src/taskboard49_api/tasks/schemas.py, src/taskboard49_api/tasks/store.py, tests/test_task_schemas.py, tests/test_task_store.py
**Covers:** AC-001.1, AC-001.2, AC-001.4, AC-001.5, AC-001.6
**Goal:** Build the validation and storage core of the feature, with no HTTP: `TaskCreate` enforces every input rule of the contract, `Task` is the output shape, and `TaskStore` holds tasks in creation order.

**Implementation notes:**
- `tasks/__init__.py`: a docstring only.
- `schemas.py`: `TitleStr = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200)]`. The length counts after stripping, and the stored title is the stripped one (A3).
- `TaskCreate.due_date: date | None = None` with a `field_validator(mode="before")`. `None` passes. A non-`str` value, or a string that does not match `^\d{4}-\d{2}-\d{2}$`, raises `ValueError`. Otherwise return `date.fromisoformat(v)`, which raises on `2027-02-30`. This blocks Pydantic's lax acceptance of timestamps and date-times.
- Keep Pydantic's default `extra="ignore"` (A8).
- `Task(id: str, title: str, due_date: date | None)`: JSON output is `"YYYY-MM-DD"` or `null`.
- `store.py`: `TaskStore` with a `threading.Lock` and a `list[Task]`. `add(title, due_date)` creates `id=str(uuid.uuid4())`, appends and returns the task. `list()` returns a copy in insertion order. A new instance is empty (AC-001.6).
- Unit tests: every accepted and rejected title and due-date example from the design's contract table, the stripping, and that two `add` calls give distinct ids and keep their order.
- Keep `mypy --strict` clean: full annotations, no `Any`.

**Done when:** `devbox run test` passes the new unit tests and `devbox run quality` is clean. The acceptance tests cannot pass yet, because the routes do not exist.

## t2 — Expose POST /tasks and GET /tasks and mount the router

**Files:** src/taskboard49_api/tasks/api.py, src/taskboard49_api/main.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7
**Goal:** Serve the contract over HTTP on the existing app, leaving `/health`, `/ready`, `/ping` and `/metrics` untouched.

**Implementation notes:**
- `api.py`: `_store = TaskStore()` at module level and `def get_task_store() -> TaskStore: return _store`.
- `router = APIRouter(tags=["tasks"])`.
- `POST /tasks`: `status_code=201`, `response_model=Task`, `body: TaskCreate`, `store: Annotated[TaskStore, Depends(get_task_store)]`. It returns `store.add(body.title, body.due_date)`. Validation happens before the handler runs, so a `422` never reaches the store.
- `GET /tasks`: `response_model=list[Task]`, returns `store.list()`.
- Use sync `def` handlers. The store's lock makes the thread pool safe.
- Log one structured event per creation (`task_created`, with `task_id`) through structlog. Never log the title.
- `main.py`: `from .tasks.api import router as tasks_router` and `app.include_router(tasks_router)` after the middleware setup. Change nothing else.

**Done when:** the acceptance tests for AC-001.1 to AC-001.7 pass in-process with `devbox run test`, the existing `tests/test_health.py` still passes, and `devbox run quality` and `devbox run security` are clean.
