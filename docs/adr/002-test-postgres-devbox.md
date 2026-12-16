# ADR-002: Test postgres devbox

**Status:** Proposed (2026-12-16)

## Context

The acceptance tests need a real Postgres. `ci.yml` is platform-owned and has no service containers, and Docker is not guaranteed on self-hosted runners.

## Decision

Tests run against a throwaway Postgres cluster started from the devbox postgresql package; each test gets its own database

## Consequences

- Tests need no service container and run the same locally and in CI; `TEST_DATABASE_URL` can point at an existing server instead.
- `devbox.json` gains `postgresql@16`, a deliberate addition to the skeleton, recorded in `docs/project-notes.md`; a `/platform:update` that drops it must be undone.
- Each test gets its own database, so tests do not share rows.
