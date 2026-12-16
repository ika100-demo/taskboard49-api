---
spec_id: 001-create-and-list-in-memory-tasks
title: Create and list in-memory tasks
status: done
priority: P1
shape: service-python
---

# 001 — Create and list in-memory tasks

## Problem

The Task API serves only `/health` and `/docs` today, so a client of taskboard49 has nowhere to record a task or read the tasks back. This spec adds the first business capability: creating tasks with a title and an optional due date, and listing them. Tasks are kept in memory only, so that the API is usable now without a database decision.

## Stories

- As a client of the Task API, I want to create a task with a title and, if I like, a due date, so that the task is recorded.
- As a client of the Task API, I want to list all tasks, so that I can see what has been recorded.
- As a client of the Task API, I want a clear error when my input is invalid, so that I can correct the request.

## Acceptance criteria

- **AC-001.1** Given the service, when a client sends `POST /tasks` with JSON `{"title": "Buy milk", "due_date": "2027-01-15"}`, then the response is `201` with JSON `{"id": <string>, "title": "Buy milk", "due_date": "2027-01-15"}`, where `id` is non-empty and differs from every other task's id. (smoke)
- **AC-001.2** Given the service, when a client sends `POST /tasks` with JSON `{"title": "Call Bob"}` (no `due_date`) or with `"due_date": null`, then the response is `201` and the returned task has `"due_date": null`.
- ~~**AC-001.3**~~ superseded by AC-002.2 on 2026-12-16: Given the service, when a client sends `GET /tasks`, then the response is `200` with a JSON array of every task created since the service started, each with `id`, `title` and `due_date` exactly as returned at creation, ordered oldest first; with no tasks created the array is `[]`. (smoke)
- **AC-001.4** Given the service, when a client sends `POST /tasks` with the `title` missing, not a string, empty, only whitespace, or longer than 200 characters, then the response is `422` naming the `title` field, and no task is added to the list.
- **AC-001.5** Given the service, when a client sends `POST /tasks` with a `due_date` that is not a calendar date in `YYYY-MM-DD` form (for example `"2027-02-30"`, `"15.01.2027"` or `"2027-01-15T10:00:00Z"`), then the response is `422` naming the `due_date` field, and no task is added to the list.
- ~~**AC-001.6**~~ superseded by AC-002.1 on 2026-12-16: Given tasks were created, when the service restarts, then `GET /tasks` returns `[]`.
- **AC-001.7** Given the service, when a client sends `GET /health`, then the response is still `200` as before this feature. (smoke) (guard)

## Non-goals

- Persisting tasks across restarts or sharing them between several running instances (a database is a later spec).
- Reading a single task, updating, completing or deleting tasks.
- Filtering, sorting options or pagination of the list.
- Authentication and authorization: `POST /tasks` and `GET /tasks` are open to any caller without credentials in every environment for now, as `/health` is; authentication is a later spec.
- Users or ownership of tasks.
- Further task fields (description, status, priority, time of day on the due date).

## Assumptions

- **A1** The resource lives at `POST /tasks` and `GET /tasks`, JSON in and out, fields `id`, `title`, `due_date` (other option: a versioned prefix such as `/v1/tasks`; affects AC-001.1, AC-001.2, AC-001.3).
- **A2** `id` is a server-generated opaque string (a UUID), never supplied by the client (other option: sequential integers; affects AC-001.1).
- **A3** `title` is 1 to 200 characters after trimming surrounding whitespace; the stored title is the trimmed one (other option: no upper limit, or keep whitespace; affects AC-001.1, AC-001.4).
- **A4** `due_date` is a date without time in ISO 8601 `YYYY-MM-DD`; dates in the past are accepted (other option: date-time with timezone, or reject past dates; affects AC-001.1, AC-001.5).
- **A5** Invalid input answers with the framework's standard `422` validation error, whose `detail` names the failing field (other option: `400` with a custom error body; affects AC-001.4, AC-001.5).
- **A6** The list is returned in creation order, oldest first, without pagination (other option: newest first; affects AC-001.3).
- **A7** No limit on the number of tasks held in memory; the service runs as one instance, since each instance would hold its own tasks (other option: a cap such as 1000 tasks answering `507`; affects AC-001.3, AC-001.6).
- **A8** Unknown extra fields in the create body are ignored (other option: reject with `422`; affects AC-001.1).

## Open questions

- ~~Are `POST /tasks` and `GET /tasks` open to any caller without authentication, in every environment the service is promoted to? (suggested: yes, open for now, as `/health` is; authentication comes with a later spec; affects AC-001.1, AC-001.3)~~ Answered 2026-12-16: yes, open to any caller in every environment for now; authentication is a later spec (see Non-goals).

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-16 created
- 2026-12-16 priority P1 proposed: P1: normal bug or feature
- 2026-12-16 amended: access question answered (open without authentication in every environment for now); authentication made a non-goal
- 2026-12-16 approved
- 2026-12-16 building
- 2026-12-16 done
- 2026-12-16 AC-001.6 superseded by AC-002.1
- 2026-12-16 AC-001.3 superseded by AC-002.2
