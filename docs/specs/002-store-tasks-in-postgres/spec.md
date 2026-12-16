---
spec_id: 002-store-tasks-in-postgres
title: Store tasks in Postgres
status: done
priority: P1
shape: service-python
parent: ika100-demo/taskboard49-gitops:001-persist-tasks-in-postgres
---

# 002 — Store tasks in Postgres

## Problem

The Task API of taskboard49 keeps its tasks in memory (taskboard49-api spec 001), so every restart, redeploy or crash empties the task list, and the API can run as one instance only, since each instance would hold its own tasks. A client therefore cannot rely on a task it created still being there, and the service cannot be scaled or rolled out without losing data. This spec moves the tasks into a Postgres database owned by the system, so that tasks survive restarts and every instance of the API sees the same tasks.

People also have no way to use tasks without calling the API by hand: the taskboard49 website shows only its starter page. This spec therefore also lets people see the list of tasks and create tasks in the web UI, backed by the Task API and its Postgres storage.

## System context

Slice of the system plan `001-persist-tasks-in-postgres` in `ika100-demo/taskboard49-gitops` for `taskboard49-api` (service-python). The system criteria and the contract below are binding: every criterion of this spec implements one of them and names it: `(system AC-<NNN>.<n>)`.

### System criteria

- **AC-001.1** Given tasks were created with `POST /tasks` (each answered `201`), when every instance of the Task API is restarted or replaced by a redeploy, then `GET /tasks` returns `200` with every one of those tasks, each with `id`, `title` and `due_date` exactly as returned at creation, ordered oldest first.
- **AC-001.2** Given the Task API runs as 2 instances, when a client creates a task with `POST /tasks` and the `201` has arrived, then every subsequent `GET /tasks`, whichever instance answers it, includes that task.
- **AC-001.3** Given the Task API runs as 2 instances, when 20 `POST /tasks` requests with distinct titles are sent concurrently, then all 20 are answered `201` with 20 distinct ids, and `GET /tasks` afterwards lists each of the 20 tasks exactly once.
- **AC-001.4** Given the database is unreachable, when a client sends `POST /tasks` with a valid body or `GET /tasks`, then the response is `503` with a JSON body `{"detail": "database unavailable"}`, and a task whose `POST` was answered `503` never appears in a later `GET /tasks`.
- **AC-001.5** Given the database is unreachable, when `GET /ready` is requested, then it answers `503`, while `GET /health` still answers `200`; and when the database is reachable again, then within 30 seconds `GET /ready` answers `200` and `POST /tasks` and `GET /tasks` succeed again without the service being restarted.
- **AC-001.6** Given the database, when a client uses `POST /tasks` and `GET /tasks`, then the request and response contract of taskboard49-api spec 001 is unchanged: the same fields, `201` and `200` on success, `422` naming the `title` or `due_date` field on invalid input, with no task stored on a `422`. (guard)

### Contract

The Task API (`taskboard49-api`) serves JSON without authentication and without a path prefix. Inside the cluster the web UI reaches it at `http://taskboard49-api`, read from `TASK_API_URL`. A `task` is `{"id": string, "title": string, "due_date": "YYYY-MM-DD" | null}`. `id` is an opaque UUID string the server generates.

### `POST /tasks`

Request body: `{"title": string, "due_date"?: "YYYY-MM-DD" | null}`. Unknown fields are ignored.

| Status | Body | When |
|---|---|---|
| `201` | the created `task` | stored and committed; the stored `title` is the trimmed one |
| `422` | FastAPI validation error: `{"detail": [{"type", "loc", "msg", "input", ...}]}` | invalid `title` (`loc` `["body","title"]`) or `due_date` (`loc` `["body","due_date"]`), or a body that is not a JSON object (`loc` starting `["body"]`); nothing is stored |
| `503` | `{"detail": "database unavailable"}` | the database is unreachable; nothing is stored, nothing is queued |

### `GET /tasks`

| Status | Body | When |
|---|---|---|
| `200` | JSON array of every stored `task`, oldest first (server creation time, then `id`); `[]` when none | database reachable |
| `503` | `{"detail": "database unavailable"}` | the database is unreachable |

### Probes

- `GET /health` → `200 {"status": "ok"}` always (liveness; it does not check the database).
- `GET /ready` → `200 {"status": "ready"}` when the database answers, else `503`. It recovers within 30 seconds of the database coming back, without a restart.
- Web UI: `/api/ready` does not call the Task API, so the start page keeps loading while the API is down.

### Rules

```yaml
rules:
  - id: title-required
    endpoint: POST /tasks
    field: title
    kind: required
    value: true
    code: missing
    provider: taskboard49-api
    consumers: [taskboard49-web]
  - id: title-min
    endpoint: POST /tasks
    field: title
    kind: min_length
    value: 1
    code: string_too_short
    provider: taskboard49-api
    consumers: [taskboard49-web]
  - id: title-max
    endpoint: POST /tasks
    field: title
    kind: max_length
    value: 200
    code: string_too_long
    provider: taskboard49-api
    consumers: [taskboard49-web]
```

Lengths count after trimming the surrounding whitespace, so a title of only whitespace breaks `title-min`. The web UI trims the title before it checks and before it sends. `title` must be a JSON string (`string_type` otherwise). `due_date` is optional, `null` or a real calendar date in `YYYY-MM-DD` form. Past dates are allowed, and the API alone checks the date (`422` at `due_date`). The web UI sends the value of its date field, or `null` when the field is empty.

### Errors

`service-python` provider:

```yaml
errors:
  status: 422
  body: {list: detail, field: loc, rule: type, message: msg}
  unlisted: {message: "Tasks are unavailable right now. Please try again."}
  shown: {taskboard49-web: fixed}
```

taskboard49-web writes its own message for each field and puts it at the field the `422` entry names (the last part of `loc`: `title` or `due_date`), for example "Enter a title of 1 to 200 characters." and "Enter a valid date.". This is a fixed-message choice (`shown: fixed`). It handles every other response the same way: a `503`, any other `5xx`, a `422` that names neither field, any other status, a body that is not the listed JSON, a refused connection or a timeout. In each case it shows "Tasks are unavailable right now. Please try again." instead of the list (on load) or above the form (on submit). It keeps the entered values, adds no task, and does not retry.

### Timeouts

- taskboard49-web → `GET /tasks` and `POST /tasks`: 5 seconds per call, with no retry. When the limit passes or the connection is refused, the web UI shows the unavailable message.
- taskboard49-api → Postgres: connect timeout 2 seconds and statement timeout 3 seconds, so a task request answers `503` within 3 seconds while the database is down or slow. That is below the web UI's 5 seconds, so the person sees the unavailable message without waiting for the web timeout. A request whose commit fails answers `503` and leaves no task behind.
- `GET /ready`: checks the database with a limit of under 1 second and answers `503` when that check fails. It never caches a failure for more than 5 seconds, so it recovers within 30 seconds of the database's return.

### Contract rules

Copy: `contract/001-persist-tasks-in-postgres.json`, from plan `001-persist-tasks-in-postgres` at `ika100-demo/taskboard49-gitops@deb6827`. The repo's contract check reads it.

| Rule | Endpoint | Field | Kind | Value | Status | Code | Role |
|---|---|---|---|---|---|---|---|
| title-max | POST /tasks | title | max_length | 200 | 422 | string_too_long | provider |
| title-min | POST /tasks | title | min_length | 1 | 422 | string_too_short | provider |
| title-required | POST /tasks | title | required | True | 422 | missing | provider |

Errors: status 422; body `detail[]` of objects with `loc`, `type`, `msg`; the message shown: the provider's message at the field; responses the contract does not list: show "Tasks are unavailable right now. Please try again.".

### Provided by the system

The gitops part of this plan wires these for this repo; rely on them, do not ask for them again:

- resource `postgres`: env `DATABASE_URL`, `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`
- replicas `2` in `dev`

### Notes for this repo

Tests for restart, two instances, concurrency and outage run against a real Postgres (not a mock); simulate the
outage by stopping or blocking the test database. The connection comes only from DATABASE_URL, which the gitops
entry injects (PG* variables are injected too; use DATABASE_URL). The in-memory store module is replaced, not kept
as a fallback. Smoke: the existing create-then-list check through the public URL stays the writing smoke; the
list line above is the read-only smoke for staging and prod.

## Stories

<!-- As a <persona>, I want <goal>, so that <benefit>. -->

## Acceptance criteria

- **AC-002.1** Given tasks were created with `POST /tasks` (each answered `201`) against a real Postgres reached through `DATABASE_URL`, when the service process is stopped and a new process is started with the same `DATABASE_URL`, then `GET /tasks` returns `200` with every one of those tasks, each with `id`, `title` and `due_date` exactly as returned at creation, ordered by the creation time the server recorded, oldest first, ties broken by `id` (system AC-001.1) (replaces AC-001.6)
- **AC-002.2** Given the service and its database, when a client sends `GET /tasks`, then the response is `200` with a JSON array of every task stored in the database, each with `id`, `title` and `due_date` exactly as returned at creation, oldest first; with no stored tasks the array is `[]` (smoke) (system AC-001.1, AC-001.6) (replaces AC-001.3)
- **AC-002.3** Given an empty Postgres database, when the service starts (also when two instances start at the same time against it), then it creates or upgrades its schema itself, without a manual step, and both instances answer `GET /ready` with `200` (system AC-001.1)
- **AC-002.4** Given two instances of the service on the same database, when a client creates a task with `POST /tasks` on one instance and the `201` has arrived, then every subsequent `GET /tasks` on either instance includes that task (system AC-001.2)
- **AC-002.5** Given two instances of the service on the same database, when 20 `POST /tasks` requests with distinct titles are sent concurrently, split across both instances, then all 20 are answered `201` with 20 distinct ids, and `GET /tasks` afterwards lists each of the 20 tasks exactly once (system AC-001.3)
- **AC-002.6** Given the database is unreachable, when a client sends `POST /tasks` with a valid body or `GET /tasks`, then the response is `503` with exactly the JSON body `{"detail": "database unavailable"}` within 3 seconds, the request is not queued or retried by the server, and a task whose `POST` was answered `503` never appears in a later `GET /tasks` after the database is back (system AC-001.4)
- **AC-002.7** Given the database is unreachable, when `GET /ready` is requested, then it answers `503` within 1 second while `GET /health` still answers `200`; and when the database is reachable again, then within 30 seconds `GET /ready` answers `200` and `POST /tasks` and `GET /tasks` succeed again without the service being restarted (system AC-001.5)
- **AC-002.8** Given the database, when a client sends `POST /tasks` with a `title` that is missing, not a string, empty, only whitespace or longer than 200 characters after trimming, or a `due_date` that is not a calendar date in `YYYY-MM-DD` form, then the response is FastAPI's `422` whose `detail` has an entry with `loc` ending in `title` (`type` `missing`, `string_type`, `string_too_short` or `string_too_long`) or in `due_date`, and no row is stored; valid requests keep answering `201` and `200` with the fields `id`, `title`, `due_date` of taskboard49-api spec 001 (system AC-001.6)

## Non-goals

## Assumptions

<!-- Spec 149: decisions taken by default, approved with the spec. One bullet each: - **A1** <the decision> (other option: <…>; affects AC-…). A revised one is struck through (~~…~~), never deleted. -->

## Open questions

<!-- Only what may not be decided by default (spec 149): security or access, money, destroying or migrating data, or a request too ambiguous to build. Approval is refused while any is open. Strike answered ones (~~…~~) and fold the answer into the criteria. -->

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-16 created from the system plan, with its criteria (spec 147)
- 2026-12-16 approved
- 2026-12-16 building
- 2026-12-16 done
