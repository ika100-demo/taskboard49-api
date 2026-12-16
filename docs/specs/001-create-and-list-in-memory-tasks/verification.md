# Verification — 001 Create and list in-memory tasks

**Result:** pass
**Commit:** c21ad52 · **Base:** 72cae98 · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-001.1 | met | `tests/test_tasks_acceptance.py::test_create_task_returns_201_with_fields`, `::test_task_ids_are_unique`, `::test_title_is_trimmed_and_extra_fields_ignored`, `::test_title_of_200_chars_accepted`; smoke `tests/test_smoke_tasks.py::test_smoke_create_task` | `src/taskboard49_api/tasks/api.py:23`, `src/taskboard49_api/tasks/store.py:16`, `src/taskboard49_api/tasks/schemas.py:9` | asserts 201, exact key set, title, due_date, non-empty id; 5 creates give 5 distinct ids |
| AC-001.2 | met | `tests/test_tasks_acceptance.py::test_due_date_missing_gives_null`, `::test_due_date_null_gives_null` | `src/taskboard49_api/tasks/schemas.py:19`, `:24` | both forms asserted 201 and `due_date is None` |
| AC-001.3 | met | `tests/test_tasks_acceptance.py::test_list_empty`, `::test_list_returns_created_tasks_oldest_first`; smoke `tests/test_smoke_tasks.py::test_smoke_list_tasks` | `src/taskboard49_api/tasks/api.py:33`, `src/taskboard49_api/tasks/store.py:21` | list equals the POST responses in order; empty list is `[]` |
| AC-001.4 | met | `tests/test_tasks_acceptance.py::test_invalid_title_rejected` (missing, int, bool, null, empty, whitespace, 201 chars, list), `::test_title_over_200_after_trim_boundary` | `src/taskboard49_api/tasks/schemas.py:9-12` | asserts 422, `["body","title"]` in `loc`, and list stays `[]` |
| AC-001.5 | met | `tests/test_tasks_acceptance.py::test_invalid_due_date_rejected` (incl. `2027-02-30`, `15.01.2027`, `2027-01-15T10:00:00Z`), `::test_past_due_date_accepted` | `src/taskboard49_api/tasks/schemas.py:21-28` | asserts 422, `["body","due_date"]` in `loc`, and list stays `[]` |
| AC-001.6 | met | `tests/test_tasks_acceptance.py::test_restart_empties_tasks` | `src/taskboard49_api/tasks/api.py:13-17`, `src/taskboard49_api/tasks/store.py:11-13` | restart simulated by a fresh `TaskStore` through the design's test seam; the store is process-local with no persistence |
| AC-001.7 | met | `tests/test_tasks_acceptance.py::test_health_still_ok`; smoke `tests/test_smoke_tasks.py::test_smoke_health_ok` | `src/taskboard49_api/main.py` (only router import and `include_router` added) | asserts 200 and `{"status": "ok"}` |

## Non-goals

No persistence, no single-task read, update, complete or delete, no filtering, sorting options or pagination, no authentication, no ownership, and no extra task fields were added. No template-owned layout was changed. ✔

## Deviations from the plan

- `tests/test_tasks_acceptance.py` and `tests/test_smoke_tasks.py` are in no task's `files`. Acceptable: these are the acceptance and smoke tests written before the build (commits `2e4a4b4`, `bdf9351`).
- The `docs/specs/001-.../` files (`spec.md` status, `plan.md`, `design.md`) are in no task's `files`. Acceptable: these are spec workflow artifacts.
- Both tasks are marked `done: true`. Nothing else deviates.

## Contract

Matches `design.md`: no route prefix, `POST /tasks` 201 with `id`/`title`/`due_date`, FastAPI's standard 422 `loc`, `GET /tasks` oldest first, `extra="ignore"` default, uuid4 ids, `due_date` before-validator. `main.py` only adds the import and `include_router`. The `task_created` log event carries only `task_id` and never the title. ✔

## Suppressions in acceptance tests

| File | Line | Rule | False positive |
|---|---|---|---|
| `tests/test_tasks_acceptance.py` | 14 | `noqa: I001` | yes: an import-order style rule on a function-local import block. It does not affect what the test asserts |
| `tests/test_tasks_acceptance.py` | 147 | `noqa: I001` | yes: same import-order style rule. It does not affect what the test asserts |

## Mutation check (report only)

13 of 15 mutants of the changed code were caught by the acceptance tests (87 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard49_api/tasks/api.py:17 return value → None`
- `src/taskboard49_api/tasks/schemas.py:11 True → False`
