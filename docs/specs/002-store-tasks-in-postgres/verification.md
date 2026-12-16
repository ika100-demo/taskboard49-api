# Verification — 002 Store tasks in Postgres

**Result:** pass
**Commit:** 652d4aa · **Base:** f171aa9 · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-002.1 | met | `tests/test_postgres_acceptance.py::test_tasks_survive_a_process_restart` | `src/taskboard49_api/tasks/store.py:14`, `src/taskboard49_api/tasks/store.py:25`, `src/taskboard49_api/db/migrations.py:12` | two real uvicorn processes in a row on the same `DATABASE_URL`; asserts `200` and the list equals the creation responses exactly, in order. Tie-break by `id` on equal `created_at` is proven by `test_list_orders_by_recorded_creation_time_then_id` (same query) |
| AC-002.2 | met | `tests/test_postgres_acceptance.py::test_list_is_empty_without_tasks`, `::test_list_returns_created_tasks_oldest_first`, `::test_list_orders_by_recorded_creation_time_then_id`, `tests/test_smoke_ac_002_2.py::test_smoke_list_tasks_ac_002_2` | `src/taskboard49_api/tasks/store.py:25-30`, `src/taskboard49_api/tasks/api.py:32` | `[]` on empty, exact equality with creation responses, row count in the DB, order by server `created_at` then `id` with planted rows; smoke checks `200`, array, fields read-only |
| AC-002.3 | met | `tests/test_postgres_acceptance.py::test_service_creates_schema_on_an_empty_database`, `::test_two_instances_start_at_once_on_an_empty_database` | `src/taskboard49_api/db/migrations.py:23-36`, `src/taskboard49_api/db/connection.py:57-66`, `src/taskboard49_api/main.py:31-38` | two processes started concurrently on an empty DB both answer `/ready` `200 {"status":"ready"}`; `tasks` table exists. Advisory xact lock serialises the migration. The upgrade path cannot be exercised yet (one migration); the versioned runner supports it |
| AC-002.4 | met | `tests/test_postgres_acceptance.py::test_task_created_on_one_instance_is_listed_by_both` | `src/taskboard49_api/tasks/store.py:14-22`, `src/taskboard49_api/db/connection.py:44-52` | two processes, writes alternate, every subsequent GET on both includes the task; commit happens before the 201 (transaction exits inside `add`) |
| AC-002.5 | met | `tests/test_postgres_acceptance.py::test_twenty_concurrent_posts_over_two_instances` | `src/taskboard49_api/tasks/store.py:14-22` | 20 concurrent POSTs split by `i % 2`; asserts all `201`, 20 distinct ids, each instance lists exactly the 20 titles and ids (sorted equality, so no duplicates) |
| AC-002.6 | met | `tests/test_postgres_acceptance.py::test_database_down_gives_503_within_3_seconds`, `::test_a_503_post_leaves_no_task_after_recovery` | `src/taskboard49_api/db/connection.py:44-55`, `src/taskboard49_api/main.py:44-46` | exact body `{"detail": "database unavailable"}`, `< 3.0 s` for POST and GET, no row after restore + 1 s wait (would catch a queue or retry); `connect_timeout=2`, `statement_timeout=3000`, no retry loop |
| AC-002.7 | met | `tests/test_postgres_acceptance.py::test_ready_503_while_health_200_then_recovers`, `::test_service_process_recovers_without_restart` | `src/taskboard49_api/main.py:65-70`, `src/taskboard49_api/db/connection.py:80-87`, `src/taskboard49_api/main.py:59-62` | `/ready` `503` in `< 1.0 s`, `/health` `200 {"status":"ok"}`; after restore `/ready` `200` within 30 s, then POST `201` and GET lists it, in-process and in a real process without restart. No failure caching (`ping` checks every time) |
| AC-002.8 | met | `tests/test_postgres_acceptance.py::test_invalid_title_gives_422_and_stores_nothing` (7 cases), `::test_invalid_due_date_gives_422_and_stores_nothing` (6 cases), `::test_valid_requests_keep_the_spec_001_fields` | `src/taskboard49_api/tasks/schemas.py:9-28`, `src/taskboard49_api/tasks/api.py:22-36` | asserts `422`, exactly one `title` entry with the stated `type` (missing, string_type, string_too_short incl. whitespace-only, string_too_long incl. 201 chars + spaces), `due_date` entry for invalid dates, zero rows; valid request keeps fields `{id, title, due_date}` with `201`/`200` |

## Non-goals

The spec lists no non-goals. No template-owned layout changed (API service, no header, footer or navigation). The in-memory store is removed, not kept as a fallback (`src/taskboard49_api/tasks/store.py`), as the spec notes require. ✔

## Deviations from the plan

- `tests/test_postgres_acceptance.py`, `tests/test_smoke_ac_002_2.py`: in no task's `files`; written by the acceptance-test phase of the build. Acceptable.
- `tests/test_tasks_acceptance.py`: in no task's `files`; removes the in-memory `store` fixture and the AC-001.3/AC-001.6 tests, exactly as design.md's test seam prescribes, and spec 001 marks both criteria superseded by AC-002.2/AC-002.1 (`docs/specs/001-create-and-list-in-memory-tasks/spec.md`). Acceptable.
- `contract/001-persist-tasks-in-postgres.json`, `docs/adr/001-postgres-access-psycopg.md`, `docs/adr/002-test-postgres-devbox.md`, `docs/adr/README.md`, `docs/backlog.md`, `docs/specs/001-.../spec.md`, spec/plan/design of 002: spec, plan and ADR workflow artefacts (the ADRs are the ones design.md names as pending). Acceptable.
- Every task (t1-t4, deps) is `done: true`. No `ux.md` (service).

## Contract

Matches `design.md` and the spec's contract: `Database`/`DatabaseUnavailable`/`get_database` signatures, `TaskStore(db)`, `get_task_store(db = Depends(get_database))`, migration SQL and `LOCK_KEY = 491002`, 503 body, `/ready` with 0.8 s ping on an executor, `/health` untouched, `DATABASE_URL` only (documented in `docs/env-vars.md`). The provider rules title-required/min/max are checked by `tests/test_contract.py` against `contract/001-persist-tasks-in-postgres.json` (green per the build's test run). ✔

## Mutation check (report only)

13 of 20 mutants tested in 86 s (time budget of 90 s, `--budget`); the score covers the tested ones.

6 of 13 mutants of the changed code were caught by the acceptance tests (46 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard49_api/db/connection.py:34 False → True`
- `src/taskboard49_api/db/connection.py:40 not dropped`
- `src/taskboard49_api/db/connection.py:66 True → False`
- `src/taskboard49_api/db/connection.py:41 True → False`
- `src/taskboard49_api/db/connection.py:46 2 → 3`
- `src/taskboard49_api/db/migrations.py:8 491002 → 491003`
- `src/taskboard49_api/db/migrations.py:34 NotEq → Eq`
