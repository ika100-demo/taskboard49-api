# Architecture decision records

| ADR | Decision |
|---|---|
| [001](001-postgres-access-psycopg.md) | Postgres is reached with psycopg 3 and raw SQL, one connection per request; the service migrates its own schema at start under an advisory lock |
| [002](002-test-postgres-devbox.md) | Tests run against a throwaway Postgres cluster started from the devbox postgresql package; each test gets its own database |
