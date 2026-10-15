# Sewa Setu — Old Age Pension Portal

An inherited Flask portal for an old-age pension scheme (Government of
Purvanchal), taken over after the vendor contract ended. This repository fixes
the critical defects, hardens security, repairs the damaged production data, and
adds an MCP interface, an evaluation dashboard, and a deployable stack — all
built **test-first** with the failing test committed before each fix.

Start with the DC's briefing (`dc-briefing.mp3`) and `BRIEF.md`, then
`INVESTIGATION.md`.

## Live deployment

| What | URL |
|---|---|
| Portal | https://34.100.253.46.sslip.io |
| Citizen MCP | https://34.100.253.46.sslip.io/mcp/citizen/ |
| Admin MCP (bearer token required) | https://34.100.253.46.sslip.io/mcp/admin/ |
| Eval dashboard | https://34.100.253.46.sslip.io/evals |
| Health (shows deployed git SHA) | https://34.100.253.46.sslip.io/healthz |
| SMS gateway console (simulated) | https://34.100.253.46.sslip.io/__gateway/ |

Admin credentials are shared with the assessors separately, never in this repo.

## What was fixed (headline)

The five highest-impact defects, by citizen harm:

1. **Deemed approval was dead** — the nightly RTPS job had been crashing for
   months, so ~4,500 overdue applications were stuck. Revived, made idempotent
   and timezone-correct, and the backlog repaired (back-dated to SLA expiry).
2. **PII / IDOR** — anyone could read any citizen's bank details via `/ack` and
   `/application`. Now ownership-checked.
3. **Corrupted names + broken Indic PDF** — names were mojibake/truncated and
   acknowledgments rendered Indic scripts as `????`. Character-safe handling and
   Unicode PDFs; damaged names repaired where exactly reversible, flagged
   otherwise (never invented).
4. **Month-end outage** — a new DB connection per request, held during slow PDF
   work, exhausted Postgres under load. Now a bounded pool that queues under
   surge, with the connection released before the PDF. Measured: errors
   2.06% → 0%, throughput +41% (see `docs/LOAD_TEST.md`).
5. **DOB day/month swap** — dates parsed month-first silently changed ages and
   locked people out. Now day-first (DD/MM/YYYY), with eligibility checked on the
   application date.

Also fixed test-first: admin privilege escalation, SQL injection in
`/status/reset`, secrets committed to the repo, unchecked captcha and OTP abuse,
weak citizen auth (bcrypt rehash + lockout + OTP reset, **without breaking the
existing mobile+DOB login**), upload validation, duplicate-application races, and
timezone/deadline correctness. Full finding → test SHA → fix SHA table in
`INVESTIGATION.md`.

## Running locally

```bash
cp .env.example .env     # fill in SECRET_KEY, DB_PASSWORD, ADMIN_*, SITE_ADDRESS
docker compose up --build -d
```

- Portal: via Caddy at `https://$SITE_ADDRESS` (set `SITE_ADDRESS=:80` for plain
  HTTP locally), or the app directly if you expose port 8000.
- SMS gateway console (simulated): `/__gateway/` — "sent" OTPs appear here.
- Health: `/healthz` (reports the running git SHA).
- Evaluations dashboard (public, read-only): `/evals`.

The database loads `seed/seed.sql` once, only when its volume is empty.

## Tests

```bash
pip install -r app/requirements.txt -r requirements-dev.txt
# a disposable Postgres on 127.0.0.1:55432 (user/pass/db = test/test/postgres):
docker run -d --name sewasetu-testdb -e POSTGRES_PASSWORD=test \
    -e POSTGRES_USER=test -e POSTGRES_DB=postgres -p 127.0.0.1:55432:5432 postgres:15
python -m pytest        # 104 tests
```

Tests run against a throwaway Postgres (fresh DB per session, truncated per
test) — never the seed/production database.

## MCP servers (Part B)

Two Model Context Protocol servers, served over streamable HTTP alongside the
portal (one ASGI process, `app/asgi.py`), both calling the same service layer as
the web routes:

- **Citizen** — `/mcp/citizen/` — apply and look up *your own* applications.
  Authenticate with a signed bearer token from `/account/mcp-token` (after login).
- **Admin** — `/mcp/admin/` — list pending, approve/reject, run deemed approval.
  Requires the `ADMIN_MCP_TOKEN` bearer token.

The servers run **stateless** (no per-session state), so they work correctly
behind multiple gunicorn workers; requests return plain JSON. Either URL form
works — `/mcp/citizen/` or `/mcp/citizen` (the server rewrites the slash-less
path in-process, no redirect). DNS-rebinding protection is on, so
the app must know its own host: set `SITE_ADDRESS` (done for you in
`docker-compose.yml`), or every external request gets `421 Invalid Host header`.
Client config (MCP Inspector, Claude Desktop) and token instructions are in
`docs/MCP_CLIENTS.md`.

Authorization is enforced and tested: a citizen can never read another citizen's
data or invoke an admin tool (`tests/test_mcp_authz.py`), and the deployment's
own Host is accepted while a forged one is rejected (`tests/test_mcp_host_header.py`).

## Data repairs

Idempotent, audited, dry-run-first migrations in `app/scripts/repair_data.py`.
Real before/after counts in `DATA_REPAIRS.md`. Nothing is wiped or re-seeded.

## Deployment

Full procedure, first-boot ordering, and the measured memory budget are in
`docs/DEPLOY.md`. On a small (≈1 GB RAM) free VM, one idempotent command does
everything — 2 GB swap, low-parallelism build, stack up, and (on first boot)
seed → migrate → repair → serve, automatically:

```bash
cp .env.example .env    # set SITE_ADDRESS=<public-ip>.sslip.io, SECRET_KEY, DB_PASSWORD, ADMIN_*
./scripts/deploy_vm.sh
```

Caddy obtains HTTPS automatically for `<ip>.sslip.io` (no DNS setup). On first
boot Postgres loads the 100k-row seed once, then the app container applies
migrations, runs the deemed-approval catch-up, and repairs corrupted names
before serving (idempotent); cron reruns the sweep nightly at 02:00 IST. The
whole stack measures ≈545 MB resident with the 100k seed — see `docs/DEPLOY.md`.

## Document index

| File | What it is |
|---|---|
| `INVESTIGATION.md` | Step-1 investigation + the full test→fix table and "what I chose not to do" |
| `SECURITY.md` | Threat model and every security fix |
| `DATA_REPAIRS.md` | The two data repairs with real before/after counts |
| `docs/LOAD_TEST.md` | Month-end load test, before/after numbers |
| `docs/DEPLOY.md` | Low-RAM (≈1 GB) VM deploy: swap, build, first-boot ordering, measured memory budget |
| `docs/MCP_CLIENTS.md` | Exact public MCP URLs, tokens, and client config (MCP Inspector, Claude Desktop) |
| `docs/DECISIONS.md` | Judgement calls made autonomously |
| `AI_USAGE.md` | How AI was used, including real mistakes caught |
| `BRIEF.md` / `prompts/PROMPT.md` | The original brief |
