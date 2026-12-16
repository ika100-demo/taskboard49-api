---
spec_id: 002-store-tasks-in-postgres
shape: service-python
spec_hash: 2a469b66b251
summary: Tasks move from memory to Postgres (psycopg 3, per-request connections, self-migrating schema), 503 on outage, DB-aware
  readiness
tasks:
- id: t1
  title: Add psycopg and the devbox postgresql package
  files: [pyproject.toml, uv.lock, devbox.json, devbox.lock]
  covers: []
  parallel_safe: true
  depends_on: []
  done: true
- id: t2
  title: Add the Postgres test harness (throwaway cluster, per-test database, service process)
  files: [tests/postgres_harness.py, tests/conftest.py, docs/project-notes.md]
  covers: []
  parallel_safe: true
  depends_on: [t1]
  done: true
- id: t3
  title: Add the db package (connection, migrations) and wire 503 handler, lifespan and /ready
  files: [src/taskboard49_api/db/__init__.py, src/taskboard49_api/db/connection.py, src/taskboard49_api/db/migrations.py,
    src/taskboard49_api/main.py, tests/test_db.py, docs/env-vars.md]
  covers: [AC-002.3, AC-002.6, AC-002.7]
  parallel_safe: true
  depends_on: [t2]
  done: true
- id: t4
  title: Replace the in-memory TaskStore with the Postgres store
  files: [src/taskboard49_api/tasks/__init__.py, src/taskboard49_api/tasks/store.py, src/taskboard49_api/tasks/api.py, tests/test_task_store.py]
  covers: [AC-002.1, AC-002.2, AC-002.4, AC-002.5, AC-002.6, AC-002.7, AC-002.8]
  parallel_safe: true
  depends_on: [t3]
  done: true
- id: deps
  title: 'Add the missing dependencies: fixture database_url'
  files: [devbox.json, devbox.lock, pyproject.toml, uv.lock]
  covers: []
  parallel_safe: false
  depends_on: []
  added_by: red-check
  done: true
---

# Plan — 002 Store tasks in Postgres

The binding contract, the signatures and the test seam are in [design.md](design.md). No gitops task: the system plan already wires `DATABASE_URL` (resource `postgres`) and `replicas: 2` in dev, and the probe paths and port are unchanged.

## t1 — Add psycopg and the devbox postgresql package

**Files:** pyproject.toml, uv.lock, devbox.json, devbox.lock
**Covers:** none (dependencies only; the build runs this before the acceptance tests)
**Goal:** Add the driver and the Postgres binaries. Nothing else.

**Implementation notes:**
- `pyproject.toml`: add `psycopg[binary]>=3.2` to `dependencies`. Regenerate `uv.lock` with `uv lock` inside `devbox shell` (never `pip`/`uv add` directly, per CLAUDE.md).
- `devbox.json`: add `"postgresql@16"` to `packages` only. Leave every recipe unchanged. `devbox.lock` changes with it.

**Done when:** `devbox run test`, `devbox run quality` and `devbox run security` pass unchanged (`pip-audit` clean for psycopg), and `initdb --version` works in `devbox shell`.

## t2 — Add the Postgres test harness (throwaway cluster, per-test database, service process)

**Files:** tests/postgres_harness.py, tests/conftest.py, docs/project-notes.md
**Covers:** none (test infrastructure the acceptance tests and unit tests use)
**Goal:** Make a real Postgres available to every test, locally and in CI, without Docker. Leave the app untouched.

**Implementation notes:**
- `tests/postgres_harness.py`:
  - `start_cluster(tmp: Path) -> (admin_url, stop)`: `initdb -D <tmp>/data -U postgres --auth=trust -E UTF8`, then `pg_ctl -D … -l <tmp>/log -w start -o "-c listen_addresses=127.0.0.1 -p <free port> -k <tmp> -c fsync=off"`, then `admin_url = postgresql://postgres@127.0.0.1:<port>/postgres`. `stop` runs `pg_ctl … -m immediate stop`.
  - `create_database(admin_url) -> url` and `drop_database(admin_url, url)` via psycopg with autocommit (`CREATE DATABASE t_<uuid hex>` / `DROP DATABASE … WITH (FORCE)`).
  - `ServiceProcess(database_url)`: the uvicorn subprocess context manager exactly as in design.md's test seam (free port, `/health` wait 20 s, `.base_url`, terminate then kill).
- `tests/conftest.py`:
  - `postgres_server` (session) uses `TEST_DATABASE_URL` when set. Otherwise it calls `start_cluster` in `tmp_path_factory`. When `initdb` is not on PATH it calls `pytest.fail` with "run inside devbox (postgresql@16)", never skip.
  - `database_url` (function, autouse) yields `None` for tests with the `smoke` marker (no cluster is started). Otherwise it creates a database, sets `DATABASE_URL` with `monkeypatch.setenv`, yields the URL and drops the database.
  - Keep the `client` fixture.
- No credentials in any URL (secrets scan): trust auth, user `postgres` without a password.
- `docs/project-notes.md` (create): one section, "Test database". It records the devbox `postgresql@16` package and the harness as a deliberate addition, says to keep the package across `/platform:update`, and documents `TEST_DATABASE_URL`.

**Done when:** `devbox run test` passes the existing suite unchanged, now with a database per test (the app still ignores it), and `devbox run quality` and `devbox run security` are clean.

## t3 — Add the db package (connection, migrations) and wire 503 handler, lifespan and /ready

**Files:** src/taskboard49_api/db/__init__.py, src/taskboard49_api/db/connection.py, src/taskboard49_api/db/migrations.py, src/taskboard49_api/main.py, tests/test_db.py, docs/env-vars.md
**Covers:** AC-002.3, AC-002.6, AC-002.7
**Goal:** Provide `Database`, `DatabaseUnavailable` and `get_database` as specified in design.md. The schema must create itself safely when two instances start at once, any DB outage must answer the exact 503 body, and `/ready` must reflect the database within 1 s.

**Implementation notes:**
- `migrations.py`: `LOCK_KEY = 491002`. `MIGRATIONS = (<migration 1 SQL from design.md>,)`. `migrate(conn)` runs `SELECT pg_advisory_xact_lock(%s)` first, then `CREATE TABLE IF NOT EXISTS schema_version`, reads the version (no row means 0), applies the rest and upserts the version.
- `connection.py`:
  - `Database.connect()` uses `psycopg.connect(url, connect_timeout=2, options="-c statement_timeout=3000")` inside `with conn.transaction()`. It maps `OperationalError`/`InterfaceError` (including on commit and close) to `DatabaseUnavailable` and never retries.
  - `ensure_schema()` sets `_schema_ready` only after a successful commit.
  - `url is None` raises `DatabaseUnavailable` and logs `database_url_missing` (structlog) once.
- `ping(timeout=0.8)` runs `ensure_schema` + `SELECT 1` on a module-level `ThreadPoolExecutor(max_workers=4)` and calls `future.result(timeout)`. It returns False on timeout or `DatabaseUnavailable`. No caching.
- `get_database()` is cached per `os.environ.get("DATABASE_URL")` (a dict guarded by a lock, or `functools.lru_cache` on a helper taking the URL).
- Log `database_unavailable` at warning level with `error=type(exc).__name__`, never the URL or the message, because those can hold credentials.
- `main.py`:
  - Add `lifespan`: a best-effort `get_database().ensure_schema()` that catches `DatabaseUnavailable` and logs it.
  - Add the exception handler `DatabaseUnavailable` → `JSONResponse(status_code=503, content={"detail": "database unavailable"})`.
  - `/ready(db = Depends(get_database))` returns `{"status": "ready"}` or that 503.
  - `/health`, `/ping` and `/metrics` stay unchanged.
- `tests/test_db.py`: migrate is idempotent; two threads migrating one empty database concurrently both succeed with version 1; a cut `OutageProxy` gives `DatabaseUnavailable` and `ping()` False in under 1 s; a missing URL gives `DatabaseUnavailable`.
- `docs/env-vars.md`: add a "Database" table with `DATABASE_URL` (example `postgresql://host:5432/<db>`, no credentials).
- `mypy --strict` stays clean.

**Done when:** the acceptance tests for AC-002.3 and the `/ready`/`/health` part of AC-002.7 pass, `tests/test_health.py` still passes against the test database, the new unit tests pass, and `devbox run quality` and `devbox run security` are clean. The tasks parts of AC-002.6/AC-002.7 pass after t4.

## t4 — Replace the in-memory TaskStore with the Postgres store

**Files:** src/taskboard49_api/tasks/__init__.py, src/taskboard49_api/tasks/store.py, src/taskboard49_api/tasks/api.py, tests/test_task_store.py
**Covers:** AC-002.1, AC-002.2, AC-002.4, AC-002.5, AC-002.6, AC-002.7, AC-002.8
**Goal:** Store and list tasks in Postgres through `Database`, in server creation order, with the spec 001 HTTP contract unchanged. Remove the in-memory store entirely, with no fallback.

**Implementation notes:**
- `store.py`: `TaskStore(db: Database)`.
  - `add` runs `INSERT INTO tasks (id, title, due_date) VALUES (%s, %s, %s) RETURNING id, title, due_date` with `uuid.uuid4()` and returns `Task(id=str(row_id), …)`.
  - `list` runs `SELECT id, title, due_date FROM tasks ORDER BY created_at, id`.
  - Delete the lock, the list and `import threading`.
- `api.py`: delete `_store`. `get_task_store(db: Annotated[Database, Depends(get_database)]) -> TaskStore`. The handlers stay sync `def` and keep the `task_created` log without the title. Validation still runs before the handler, so a `422` never touches the DB.
- `tasks/__init__.py`: docstring "Task feature: schemas and Postgres store."
- `tests/test_task_store.py`: rewrite it against the autouse `database_url` (`TaskStore(Database(database_url))`): a new database lists `[]`; `add` gives distinct ids and keeps the order; a title round-trips trimmed as given; a cut proxy raises `DatabaseUnavailable` and leaves no row after restore.
- Never retry on `DatabaseUnavailable`: let it propagate to the app handler (503).

**Done when:** the acceptance tests for AC-002.1, AC-002.2, AC-002.4, AC-002.5, AC-002.6, AC-002.7 and AC-002.8 pass, plus the surviving spec 001 acceptance tests and `tests/test_contract.py`, all against Postgres. `devbox run quality` and `devbox run security` are clean.

## deps — Add the missing dependencies

The red check found these missing; add each to the dependency files only.

- fixture database_url (tests: tests/test_postgres_acceptance.py::test_a_503_post_leaves_no_task_after_recovery, tests/test_postgres_acceptance.py::test_database_down_gives_503_within_3_seconds, tests/test_postgres_acceptance.py::test_invalid_due_date_gives_422_and_stores_nothing[15.01.2027], tests/test_postgres_acceptance.py::test_invalid_due_date_gives_422_and_stores_nothing[2027-01-15T10:00:00Z], tests/test_postgres_acceptance.py::test_invalid_due_date_gives_422_and_stores_nothing[2027-02-30], tests/test_postgres_acceptance.py::test_invalid_due_date_gives_422_and_stores_nothing[20270115], tests/test_postgres_acceptance.py::test_invalid_due_date_gives_422_and_stores_nothing[], tests/test_postgres_acceptance.py::test_invalid_due_date_gives_422_and_stores_nothing[not a date], tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing[body0-missing], tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing[body1-string_type], tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing[body2-string_type], tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing[body3-string_too_short], tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing[body4-string_too_short], tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing[body5-string_too_long], tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing[body6-string_too_long], tests/test_postgres_acceptance.py::test_list_is_empty_without_tasks, tests/test_postgres_acceptance.py::test_list_orders_by_recorded_creation_time_then_id, tests/test_postgres_acceptance.py::test_list_returns_created_tasks_oldest_first, tests/test_postgres_acceptance.py::test_ready_503_while_health_200_then_recovers, tests/test_postgres_acceptance.py::test_service_creates_schema_on_an_empty_database, tests/test_postgres_acceptance.py::test_service_process_recovers_without_restart, tests/test_postgres_acceptance.py::test_task_created_on_one_instance_is_listed_by_both, tests/test_postgres_acceptance.py::test_tasks_survive_a_process_restart, tests/test_postgres_acceptance.py::test_twenty_concurrent_posts_over_two_instances, tests/test_postgres_acceptance.py::test_two_instances_start_at_once_on_an_empty_database, tests/test_postgres_acceptance.py::test_valid_requests_keep_the_spec_001_fields)
