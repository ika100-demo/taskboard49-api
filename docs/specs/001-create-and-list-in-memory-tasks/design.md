# Design — 001 Create and list in-memory tasks

## Decisions

- Tasks live in a `tasks/` subpackage of `taskboard49_api` (schemas, store, router), mounted on the existing `app` in `main.py` with `app.include_router`. This keeps `main.py` as the composition root and gives the later database spec one module (`store.py`) to replace.
- The store is a process-local `TaskStore` (a list guarded by a `threading.Lock`, because FastAPI runs sync endpoints in a thread pool). Routes get it through the FastAPI dependency `get_task_store()`, which returns one module-level instance. A restart creates a new process and so an empty store (AC-001.6). Tests swap in a fresh store with `app.dependency_overrides` (see "Test seam").
- Validation uses Pydantic v2 and FastAPI's standard `422` (assumption A5). `due_date` gets an explicit before-validator, because Pydantic's lax `date` parsing also accepts Unix timestamps and midnight date-times, which AC-001.5 rejects.
- `id` is `str(uuid.uuid4())` (A2). Unknown body fields are ignored, which is Pydantic's default `extra="ignore"` (A8).
- No ADR: the in-memory store is temporary and local to this feature. The database spec will make the storage decision that lasts.
- Single instance (A7): the gitops entry must keep `replicas: 1` while tasks live in memory. Raising it would split the list between pods. This is listed as a human step in plan.md, because the current value cannot be checked from this repo.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard49_api/tasks/__init__.py` | package marker (docstring only) | new |
| `src/taskboard49_api/tasks/schemas.py` | `TaskCreate` (input + validation), `Task` (output) | new |
| `src/taskboard49_api/tasks/store.py` | `TaskStore`: `add(title, due_date) -> Task`, `list() -> list[Task]` | new |
| `src/taskboard49_api/tasks/api.py` | `router` with `POST /tasks` and `GET /tasks`, plus `get_task_store()` | new |
| `src/taskboard49_api/main.py` | `from .tasks.api import router as tasks_router`; `app.include_router(tasks_router)` | changed |

## Contract

The routes have no prefix (A1) and need no authentication (see the spec's Non-goals). JSON goes in and out.

### `POST /tasks`

Request body (a JSON object):

| Field | Type | Rule |
|---|---|---|
| `title` | string, required | Must be a JSON string; integers, booleans and null are rejected. Surrounding whitespace is stripped first. After that it must be 1 to 200 characters long. The stripped value is stored. (AC-001.1, AC-001.4) |
| `due_date` | string or null, optional | Missing or `null` gives `null` (AC-001.2). Otherwise it must be a JSON string matching `^\d{4}-\d{2}-\d{2}$` that is a real calendar date (`date.fromisoformat` succeeds). Past dates are allowed (A4). Rejected examples: `"2027-02-30"`, `"15.01.2027"`, `"2027-01-15T10:00:00Z"`, `"2027-01-15T00:00:00"`, `20270115`. (AC-001.5) |
| any other field | — | ignored (A8) |

- `201 Created` returns `{"id": str, "title": str, "due_date": "YYYY-MM-DD" | null}`. `id` is a UUID4 string that is unique per task (AC-001.1).
- `422 Unprocessable Entity` uses FastAPI's standard body: `{"detail": [{"type": str, "loc": ["body", "<field>"], "msg": str, "input": ..., ...}]}`. On a title error at least one entry has `loc == ["body", "title"]`, and on a due-date error at least one has `loc == ["body", "due_date"]`. A body that is not a JSON object also gets `422`, with `loc` starting `["body"]`. On a `422` no task is stored (AC-001.4, AC-001.5).

### `GET /tasks`

- `200 OK` returns `[{"id": str, "title": str, "due_date": "YYYY-MM-DD" | null}, ...]`: every stored task, oldest first, each exactly as `POST` returned it. With no tasks the body is `[]` (AC-001.3, AC-001.6).

### Unchanged

`GET /health` still returns `200 {"status": "ok"}` (AC-001.7). `/ready`, `/ping` and `/metrics` are unchanged too.

### Python signatures

```python
# tasks/schemas.py
TitleStr = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200)]

class TaskCreate(BaseModel):
    title: TitleStr
    due_date: date | None = None   # field_validator("due_date", mode="before"): None passes;
                                   # non-str or regex mismatch -> ValueError; else date.fromisoformat

class Task(BaseModel):
    id: str
    title: str
    due_date: date | None          # serialises as "YYYY-MM-DD" / null

# tasks/store.py
class TaskStore:
    def add(self, title: str, due_date: date | None) -> Task: ...   # uuid4 id, append under lock
    def list(self) -> list[Task]: ...                                # copy, insertion order

# tasks/api.py
router = APIRouter()
def get_task_store() -> TaskStore: ...                               # module-level singleton
@router.post("/tasks", status_code=201, response_model=Task)
def create_task(body: TaskCreate, store: Annotated[TaskStore, Depends(get_task_store)]) -> Task: ...
@router.get("/tasks", response_model=list[Task])
def list_tasks(store: Annotated[TaskStore, Depends(get_task_store)]) -> list[Task]: ...
```

### Test seam (for the acceptance tests)

In-process tests isolate state by overriding the dependency, and they simulate a restart (AC-001.6) the same way:

```python
from taskboard49_api.main import app
from taskboard49_api.tasks.api import get_task_store
from taskboard49_api.tasks.store import TaskStore

app.dependency_overrides[get_task_store] = lambda: store   # store = TaskStore(); "restart" = a new TaskStore()
# ... and app.dependency_overrides.clear() in teardown
```

Smoke tests (AC-001.1, AC-001.3, AC-001.7) reach the service only through `smoke_base_url`. The create check uses a `smoke-<uuid>` title and is marked `@pytest.mark.writes`. The list check only reads: it asserts `200` and a JSON array whose items each have `id`, `title` and `due_date`. It does not assert `[]`, because other data may exist.

## Data

There is no persistent data. The list of `Task` objects exists only in memory, in the process.
