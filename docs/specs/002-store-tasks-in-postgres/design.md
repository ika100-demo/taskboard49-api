# Design — 002 Store tasks in Postgres

## Decisions

- **Driver: psycopg 3 (`psycopg[binary]`), raw SQL, no ORM.** The feature has one table and two queries. SQLAlchemy and Alembic would add two dependencies and a second way of describing the schema, and buy nothing at this size. The binary wheel bundles libpq, so the `python:3.12-slim` image needs no apt packages. ADR (pending, see the report): `cplat adr add postgres-access-psycopg --decision "Postgres is reached with psycopg 3 and raw SQL, one connection per request; the service migrates its own schema at start under an advisory lock"`.
- **One connection per request, no pool.** Each DB operation opens a connection with `connect_timeout=2` and `options="-c statement_timeout=3000"`, runs one transaction and closes the connection. With this design no broken connection or reconnect backoff lingers after an outage, so recovery is immediate once the database answers (AC-002.7: within 30 s, no restart). It also never queues or retries a request (AC-002.6). The cost is one TCP handshake plus auth per request (a few ms in-cluster), which is acceptable for this API. A pool is a later optimisation. It would have to prove the 30 s recovery, which `psycopg_pool`'s exponential reconnect backoff (up to 5 min) does not guarantee.
- **The service owns its schema (AC-002.3).** A small versioned migration runner (`db/migrations.py`) runs in one transaction that first takes `pg_advisory_xact_lock(491002)`. Two instances that start at once therefore serialise, and the second one finds the work done. It runs at start (lifespan, best-effort: a database that is down at start does not crash the process) and lazily before the first query of a `Database` (flag `_schema_ready`). `/ready` also triggers it, so the kubelet probe creates the schema on a fresh database.
- **`DATABASE_URL` only, read lazily.** `get_database()` reads `os.environ["DATABASE_URL"]` on every call and returns one cached `Database` per URL value. Importing the app therefore never needs the database, and `TestClient(app)` works without a lifespan. A test that changes the env var gets a fresh `Database`, with a fresh schema flag. The `PG*` variables are ignored by our code (spec note). When the variable is missing, every DB call raises `DatabaseUnavailable` (503, ready 503) and logs `database_url_missing` once.
- **Server-recorded order.** `created_at timestamptz NOT NULL DEFAULT clock_timestamp()` is set by Postgres, so every instance shares one clock. `GET /tasks` orders `created_at, id` (AC-002.1, AC-002.2). `id` stays `uuid4` generated in Python (spec 001) and is stored as `uuid`.
- **Outage → 503.** `psycopg.OperationalError` (connection refused, connect timeout, `QueryCanceled` from the statement timeout, connection lost during commit) and `psycopg.InterfaceError` become `DatabaseUnavailable`, which one app-level exception handler turns into `503 {"detail": "database unavailable"}`. Other psycopg errors are bugs and stay `500`. Logs carry the error class only, never the URL, because the URL holds credentials. Known limit: if the connection drops after Postgres committed but before the acknowledgement arrives, the client gets `503` for a stored row. No single-database design can rule this out. The outage tests cut the database before the request, so they never hit this window.
- **`/ready` deadline.** libpq rounds `connect_timeout` up to 2 s, so the check (`ensure_schema()` then `SELECT 1`) runs on a small module-level `ThreadPoolExecutor` and is abandoned after 0.8 s (AC-002.7: 503 within 1 s). Nothing is cached: every probe checks afresh, so it never holds a failure for more than 5 s.
- **Test Postgres from devbox.** CI's `ci.yml` is platform-owned and has no service containers, and Docker is not guaranteed on self-hosted runners. The repo therefore adds the devbox package `postgresql@16` (plan t1, dependency-only), and a session fixture (plan t2) starts a throwaway cluster (`initdb` + `pg_ctl`, trust auth, 127.0.0.1, free port) in a temp dir. `TEST_DATABASE_URL`, when set, is used instead (an admin URL with CREATEDB). Each test gets its own fresh database. ADR (pending): `cplat adr add test-postgres-devbox --decision "Tests run against a throwaway Postgres cluster started from the devbox postgresql package; each test gets its own database"`. This is recorded in `docs/project-notes.md` as a deliberate addition to the skeleton.
- No notes for the architect are departed from: real Postgres in the tests, outage through `OutageProxy`, `DATABASE_URL` only, and the in-memory store replaced (not kept as a fallback).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard49_api/db/__init__.py` | re-exports `Database`, `DatabaseUnavailable`, `get_database` | new |
| `src/taskboard49_api/db/connection.py` | `Database` (connect, ensure_schema, ping), `DatabaseUnavailable`, `get_database()` | new |
| `src/taskboard49_api/db/migrations.py` | `MIGRATIONS: tuple[str, ...]`, `migrate(conn)` under the advisory lock | new |
| `src/taskboard49_api/tasks/store.py` | `TaskStore(db)`: `add`, `list` on Postgres (replaces the in-memory store) | changed |
| `src/taskboard49_api/tasks/api.py` | `get_task_store` builds `TaskStore(get_database())` through `Depends` | changed |
| `src/taskboard49_api/main.py` | lifespan (best-effort migrate), `DatabaseUnavailable` → 503 handler, `/ready` checks the DB | changed |
| `tests/postgres_harness.py` | throwaway cluster, per-test database, `ServiceProcess` (uvicorn subprocess) | new (test infra) |
| `tests/conftest.py` | fixtures `postgres_server`, `database_url` (autouse), `client` | changed (test infra) |

## Contract

The HTTP contract of spec 001 is unchanged for `201`/`200`/`422` (AC-002.8). This spec adds the following.

### `POST /tasks`

| Status | Body | When |
|---|---|---|
| `201` | `{"id": str(uuid), "title": str (trimmed), "due_date": "YYYY-MM-DD" \| null}` | row inserted and committed |
| `422` | FastAPI `{"detail": [{"type", "loc", "msg", "input", ...}]}`, `loc` `["body","title"]` (`missing`, `string_type`, `string_too_short`, `string_too_long`) or `["body","due_date"]` | validation fails before the handler runs, so no DB call is made and no row is written |
| `503` | exactly `{"detail": "database unavailable"}` | DB unreachable, connect timeout (2 s), statement timeout (3 s), or commit failed. No row, no retry, no queue. |

### `GET /tasks`

| Status | Body | When |
|---|---|---|
| `200` | JSON array of every row, `ORDER BY created_at, id`, each `{"id", "title", "due_date"}` exactly as returned at creation; `[]` when empty | DB reachable |
| `503` | exactly `{"detail": "database unavailable"}` | as above |

### Probes

- `GET /health` → `200 {"status": "ok"}`, always, and never touches the DB.
- `GET /ready` → `200 {"status": "ready"}` when the schema is in place and `SELECT 1` answers within 0.8 s. Otherwise it answers `503 {"detail": "database unavailable"}` within 1 s. No caching.

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | _(unset → 503 on every DB call, ready 503)_ | libpq URL, e.g. `postgresql://host:5432/<db>` (injected by the gitops entry with credentials) |

### Python signatures

```python
# db/connection.py
class DatabaseUnavailable(Exception): ...

class Database:
    def __init__(self, url: str | None) -> None: ...
    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection[TupleRow]]:
        """Ensures schema once, opens a connection (connect_timeout=2, statement_timeout=3000ms),
        yields it inside a transaction, commits on exit, closes. OperationalError/InterfaceError
        (also on commit) -> DatabaseUnavailable. No retry."""
    def ensure_schema(self) -> None: ...          # migrate() once per instance; DatabaseUnavailable on failure
    def ping(self, timeout: float = 0.8) -> bool: ...  # ensure_schema + SELECT 1 on the executor, False on timeout/error

def get_database() -> Database: ...               # cached per current os.environ.get("DATABASE_URL")

# db/migrations.py
LOCK_KEY = 491002
MIGRATIONS: tuple[str, ...]                        # index i = version i+1, SQL only
def migrate(conn: psycopg.Connection[TupleRow]) -> int:
    """In the caller's transaction: pg_advisory_xact_lock(LOCK_KEY); CREATE TABLE IF NOT EXISTS
    schema_version(version int NOT NULL); apply MIGRATIONS[current:]; store the new version; return it."""

# tasks/store.py
class TaskStore:
    def __init__(self, db: Database) -> None: ...
    def add(self, title: str, due_date: date | None) -> Task: ...   # INSERT ... RETURNING id, title, due_date
    def list(self) -> list[Task]: ...                                # SELECT ... ORDER BY created_at, id

# tasks/api.py
def get_task_store(db: Annotated[Database, Depends(get_database)]) -> TaskStore: ...
```

`main.py`: `app.add_exception_handler(DatabaseUnavailable, ...)` returns `JSONResponse(503, {"detail": "database unavailable"})`. `/ready` uses `Depends(get_database)` and returns that same 503 when `ping()` is False.

### Test seam (for the acceptance tests)

- **Fixtures (`tests/conftest.py`, from plan t2):**
  - `postgres_server` (session) yields an admin URL.
  - `database_url` (function, **autouse**) creates a fresh database `t_<hex>`, sets `DATABASE_URL` to it with `monkeypatch.setenv`, yields the URL and drops the database `WITH (FORCE)` afterwards. Tests marked `smoke` get `None`, and no cluster is started.
  - `client` stays `TestClient(app)`.

  Because `get_database()` reads the env on each call, the in-process app, the default `contract_send` and `tests/test_health.py` all use the test database without overrides.
- **In-process outage:** `with OutageProxy.for_url(database_url) as proxy:`, then `app.dependency_overrides[get_database] = lambda: db`, where `db = Database(proxy.url)` is built once. `proxy.cut()` / `proxy.restore()`. Clear the overrides in teardown.
- **Processes (restart, two instances):** `tests/postgres_harness.ServiceProcess(database_url)` is a context manager. It starts `sys.executable -m uvicorn taskboard49_api.main:app --host 127.0.0.1 --port <free>` with `DATABASE_URL` in its env, waits up to 20 s for `/health` 200, exposes `.base_url` and terminates on exit (`terminate()`, then `kill()` after 5 s). A restart is: leave the context, then open a new `ServiceProcess` with the same URL. Two instances are two concurrent contexts. Outage across processes: pass `proxy.url` as the URL.
- **Spec 001 acceptance tests (`tests/test_tasks_acceptance.py`):**
  - Their `store` fixture (which built `TaskStore()` in memory) goes. The autouse `database_url` already gives each test an empty database, so `tclient` becomes plain `TestClient(app)`.
  - `test_restart_empties_tasks` (AC-001.6) is withdrawn, because AC-002.1 replaces it.
  - The AC-001.3 list tests are replaced by AC-002.2.

## Data

```sql
-- migration 1
CREATE TABLE tasks (
    id         uuid        PRIMARY KEY,
    title      text        NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date   date        NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX tasks_created_at_id_idx ON tasks (created_at, id);
```

`schema_version(version int NOT NULL)` holds one row, the number of applied migrations. Migrations are forward-only and additive. A later removal follows expand/contract, because two instances of different versions may run during a rollout.
