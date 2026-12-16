# ADR-001: Postgres access psycopg

**Status:** Proposed (2026-12-16)

## Context

Spec 002 moves tasks from memory to Postgres: one table, two queries. Several instances run at once, a database outage must answer 503 and recover within 30 s without a restart, and the `python:3.12-slim` image has no apt packages.

## Decision

Postgres is reached with psycopg 3 and raw SQL, one connection per request; the service migrates its own schema at start under an advisory lock

## Consequences

- No ORM or Alembic: one dependency (`psycopg[binary]`, libpq bundled), one way of describing the schema.
- One connection per request, no pool: no broken connection lingers after an outage, so recovery is immediate. It costs a handshake per request; a pool is a later optimisation that must still prove the 30 s recovery.
- The advisory lock serialises instances that start at once. A later schema change must be a new entry in `MIGRATIONS`, never an edit of an applied one.
