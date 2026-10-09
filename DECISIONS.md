# Decisions log

Judgement calls made autonomously while fixing Sewa Setu, for LohithG to review.
Format: **what** — options considered — **why**.

## D1 — Keep one Flask app with an extracted service layer (no microservices)
Options: (a) leave logic in route handlers, (b) extract a `services.py` shared by
web routes and the MCP servers, (c) split into services. **Chose (b).** PROMPT.md
forbids microservices and requires the MCP tools to call the *same* functions as
the web routes; a single in-process service module satisfies both and keeps the
1 GB-VM footprint small.

## D2 — Test against a disposable Postgres, not SQLite or mocks
Options: SQLite in-memory, mocked DB, real Postgres container. **Chose real
Postgres** (throwaway container, fresh DB per session, truncate per test) because
the bugs are Postgres-specific (connection exhaustion, `%s` vs string-formatted
SQL, UTF-8 column widths) and SQLite would hide them.

## D3 — HTTP/behaviour-level tests where possible
Tests drive the Flask test client or the service functions directly, so they
survive the service-layer refactor instead of pinning internal structure.
