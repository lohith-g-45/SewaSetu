# Deploying Sewa Setu on a small (≈1 GB RAM) VM

The whole stack — Postgres with a 100k-row production-sized seed, the ASGI app
(portal + both MCP servers), a nightly scheduler, the simulated SMS gateway, and
Caddy for automatic HTTPS — is designed to run on a free-tier 1 GB VM. The one
thing a 1 GB box needs that a laptop doesn't is **swap**: the image build and the
first-boot seed load are the only moments memory spikes, and a 2 GB swapfile
absorbs them.

## One command

From the repo root on the VM:

```bash
cp .env.example .env     # set SECRET_KEY, DB_PASSWORD, ADMIN_*, ADMIN_MCP_TOKEN,
                         # and SITE_ADDRESS=<public-ip>.sslip.io
./scripts/deploy_vm.sh
```

`deploy_vm.sh` is idempotent and does, in order:

1. **Creates a 2 GB swapfile** at `/swapfile` (if absent), enables it, persists
   it in `/etc/fstab`, and sets `vm.swappiness=10` (prefer RAM, use swap only
   under real pressure). Skips cleanly if swap already exists.
2. **Builds images with low parallelism** — one image at a time
   (`COMPOSE_PARALLEL_LIMIT=1`, `docker compose build --parallel=false`) with
   `MAKEFLAGS=-j1`, so peak build memory stays low. Our wheels
   (`psycopg2-binary`, `bcrypt`, `fpdf2`) are prebuilt, so the build itself is
   light; the low-parallelism flags are the safety margin.
3. **Brings the stack up.** Postgres loads `app/schema.sql` then `seed/seed.sql`
   exactly once, via `/docker-entrypoint-initdb.d`, only when its data volume is
   empty.
4. **Runs migrations + repair + catch-up on first boot, automatically.** The app
   container waits for Postgres, then `app/deploy/entrypoint.sh` runs
   `scripts/migrate.py` (idempotent schema migrations), the RTPS
   deemed-approval catch-up, and `scripts/repair_data.py --names-only`
   (idempotent mojibake/truncated-name repair) **before** gunicorn starts
   serving. So the seed is loaded, then migrated, then repaired, with no manual
   step. (Running it twice is a no-op — covered by
   `tests/test_data_repair.py::test_deploy_repair_is_idempotent_on_rerun`.)
5. **Waits for `/healthz` and smoke-tests** the public URL.

## First-boot ordering (why it's safe)

```
db initdb:   schema.sql  ──▶  seed.sql (100k rows)   [once, empty volume only]
                │
                ▼ (db healthcheck passes)
app entrypoint: migrate.py ──▶ deemed_approval.py ──▶ repair_data.py --names-only ──▶ gunicorn
```

`seed.sql` is a `pg_dump` against the **base** schema, so it loads before
migrations add their columns — the migrations then add `name_review`, OTP
hardening columns, etc. with safe defaults. Nothing re-seeds or wipes on
subsequent boots: the seed scripts only run on an empty volume, and the repair
is idempotent.

## Measured memory budget (fits 1 GB with swap)

Measured on the 100k-row seed (`seed/seed.sql` = 100,002 applications +
100,002 portal_users):

| Component | Resident memory | Notes |
|---|---|---|
| Postgres (idle, 100k loaded) | ~154 MB | tuned: `shared_buffers=128MB`, `work_mem=4MB`, `maintenance_work_mem=48MB`, `max_connections=50` |
| App, per gunicorn worker | ~115 MB | 2 workers → ~230 MB (shared pages make the real figure lower) |
| Scheduler (cron idle) | ~40 MB | spikes ~+100 MB only while the nightly job runs |
| SMS gateway | ~30 MB | internal only |
| Caddy | ~25 MB | |
| **Steady-state total** | **≈ 545 MB** | comfortably under 1 GB |

On-disk the 100k seed is tiny: **55 MB** total (applications 33 MB incl.
indexes, portal_users 15 MB). The RAM headroom between ~545 MB steady-state and
1 GB covers query bursts and the nightly job; the 2 GB swapfile covers the build
and the one-time seed-load spike. You can reproduce these numbers with
`scripts/run_agent_evals.sh`-style scratch loads or by loading `seed/seed.sql`
into a scratch database and checking `pg_database_size` + `docker stats`.

### If you have even less than 1 GB

Drop the app to a single worker (`--workers 1` in `app/Dockerfile`, saving
~115 MB) and lower `DB_POOL_MAX`. The scheduler and smsgw can also be stopped
between runs if you only need the portal.

## Verifying after deploy

```bash
curl -s https://$SITE_ADDRESS/healthz          # {"status":"ok","git_sha":...}
./scripts/smoke_test.sh https://$SITE_ADDRESS  # end-to-end apply + status + MCP
open https://$SITE_ADDRESS/evals               # agent-scenario + unit-check dashboard
```

Caddy obtains HTTPS automatically for `<ip>.sslip.io` with no DNS setup. The
nightly deemed-approval runs at 02:00 IST via the scheduler container's cron.

## MCP clients

Both MCP servers are reachable at (either form — the slash-less path is
rewritten in-process, no redirect):

- `https://$SITE_ADDRESS/mcp/citizen/`  (or `/mcp/citizen`)
- `https://$SITE_ADDRESS/mcp/admin/`  (or `/mcp/admin`)

DNS-rebinding protection stays on; the app allows its own host via `SITE_ADDRESS`
(passed through `docker-compose.yml`). If you ever see **421 "Invalid Host
header"**, `SITE_ADDRESS` is missing or wrong in the app container's env — fix
`.env` and `docker compose up -d app`. Client config JSON (MCP Inspector,
Claude Desktop) and how to get tokens are in `docs/MCP_CLIENTS.md`.

## Running the evals on the live VM

The `/evals` dashboard should show a run made on the live VM, including a
non-destructive probe of the public URL — the check that would have caught the
421. One command does it, in Docker, with no Python on the host and no git push:

```bash
./scripts/run_live_evals.sh
```

It reads `.env`, then runs a one-off container of the deployed image that:
- creates an **isolated** eval database (production data is never touched),
- runs the 10 agent scenarios + 9 unit checks against a throwaway instance of
  the same image on that eval DB,
- runs a **live probe** against `https://$SITE_ADDRESS` (MCP `initialize` on
  both endpoints — a 421 is a FAIL — plus unauthenticated calls refused),
- writes `results.json` to the `evalresults` volume that the running app serves,
  so `https://$SITE_ADDRESS/evals` updates immediately.

Why the agent scenarios don't run against the public URL directly: they seed and
**truncate** their database, which against production would wipe the real data.
So they run on the isolated eval DB via the same image, while the public
endpoint is exercised by the non-destructive probe.

To commit that live run into the repo afterwards, the script prints the copy
commands:

```bash
docker compose cp app:/var/sewasetu/evals/results.json evals/results.json
docker compose cp app:/var/sewasetu/evals/transcripts/. evals/transcripts/
```
