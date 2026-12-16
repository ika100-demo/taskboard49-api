# Project notes

## Test database

Tests run against a real Postgres, not a mock. This is a deliberate addition to the skeleton (spec 002).

- `devbox.json` lists the package `postgresql@16`. Keep it across `/platform:update`.
- `tests/postgres_harness.py` starts a throwaway cluster (`initdb` + `pg_ctl`, trust auth, 127.0.0.1, free port) in a temp dir, once per test session. It also holds `ServiceProcess`, a uvicorn subprocess for restart and multi-instance tests.
- `tests/conftest.py` gives every test its own database through the autouse fixture `database_url` and sets `DATABASE_URL` to it. Tests marked `smoke` get `None` and start no cluster.
- Without `initdb` on the PATH the run fails with "run inside devbox (postgresql@16)"; it never skips.
- `TEST_DATABASE_URL`: when set, it is used instead of the throwaway cluster. It is an admin URL of a server where the user may `CREATE DATABASE`, for example `postgresql://postgres@127.0.0.1:5432/postgres`. Keep credentials out of the repository.
