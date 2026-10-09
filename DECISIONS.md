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

## D4 — Overdue-but-under-60 applications are flagged, never auto-approved
Options: (a) deem-approve every overdue PENDING row (simplest, matches a naive
reading of "15 days = approved"), (b) deem-approve only rows that were actually
eligible (60+) and flag the rest. **Chose (b).** Deemed approval is a legal
consequence of *eligible* inaction; auto-approving someone who never qualified
would create wrongful pension entitlements that are hard to claw back. 73 such
rows are left PENDING and flagged for the DC. Recorded in DATA_REPAIRS.md.

## D5 — Repair name *encoding* only where exactly reversible; flag everything else
Options: (a) best-effort "clean up" all odd-looking names, (b) repair only
mojibake that round-trips exactly, flag all truncation for human
re-verification, never invent. **Chose (b).** A pension record's name must be
trustworthy; guessing a truncated name risks paying the wrong person or failing
KYC. 60 mojibake rows are repaired (the latin-1→utf-8 reversal re-encodes to the
exact stored bytes); 435 truncated rows are flagged, unchanged. No name is
invented. Recorded in DATA_REPAIRS.md.

## D7 — Under a surge, wait briefly for a connection instead of erroring
Options: (a) fixed pool that raises when exhausted, (b) a pool that queues —
`get_db` waits up to a few seconds for a free connection, and `put_db` never
turns a pool bookkeeping hiccup into a 500. **Chose (b).** Measured under a
month-end surge (see LOAD_TEST.md): error rate fell from 2.06% to 0% and
throughput rose 41%, at the cost of slightly higher p99 latency. A citizen
waiting a few hundred ms beats an outage.

## D6 — Per-mobile rate limits in the app; per-IP limiting at the proxy
Options: (a) implement per-IP limiting inside Flask, (b) keep per-mobile/per-OTP
limits in the app and let the reverse proxy (Caddy) own per-IP limits. **Chose
(b).** The app sits behind a proxy, so the client IP it sees is the proxy's; IP
limiting belongs where the real client IP is known. The app enforces the limits
tied to identity it *does* own (per-mobile OTP sends, per-account login
attempts/lockout). Per-IP limits must be generous enough not to block a
legitimate month-end spike from a shared CSC/kiosk IP.
