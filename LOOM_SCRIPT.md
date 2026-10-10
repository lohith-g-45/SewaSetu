# Loom walkthrough script

A ~6–8 minute demo. Keep the repo, a terminal, and a browser open. Timings are
rough; speak to what's on screen.

---

## 0. Intro (0:00–0:40)
"This is Sewa Setu, an old-age pension portal I inherited with a dead
deemed-approval job, leaking citizen data, corrupted names, a month-end outage,
and a date bug. I fixed it test-first — every fix has a failing test committed
before it — repaired the damaged data, added an MCP interface and an evaluation
dashboard, and made it deployable. Let me show you."

Show `INVESTIGATION.md` — the ranked top 5 and, lower down, the finding → test
SHA → fix SHA table. "This table is the spine of the whole project."

## 1. Test-first discipline (0:40–1:40)
Pick finding #1 (deemed approval). In the terminal:
```
git show 0bdc664 --stat     # the failing test
git show e293af1 --stat     # the fix
```
"The test was committed first and fails against the inherited code; the fix
comes in a separate commit and makes it pass." Then:
```
python -m pytest -q         # 104 passing
```

## 2. The top-5 fixes (1:40–3:00)
Narrate briefly, showing code or the table:
- Deemed approval revived, idempotent, IST, back-dated to SLA expiry; under-60
  overdue rows flagged not approved.
- IDOR: `/ack` and `/application` now ownership-checked — show
  `can_access_application`.
- Names: character-safe sanitize + Noto-font Unicode PDF (open a generated ack
  with an Assamese name).
- Month-end: pooled connections released before the PDF (point at
  `services.get_db` / the `/ack` route).
- DOB parsed day-first (show `services.parse_dob`), eligibility on the
  application date.

## 3. Data repairs (3:00–4:00)
Open `DATA_REPAIRS.md`. "On a fresh copy of the seed: 4,457 overdue-and-eligible
applications deemed-approved and back-dated; 73 under-60 flagged, not approved;
60 mojibake names repaired exactly; 435 truncated names flagged — zero invented."
Show the dry-run:
```
python app/scripts/repair_data.py --dry-run
```
"Dry-run first, idempotent, audited — nothing wiped or re-seeded."

## 4. MCP servers (4:00–5:00)
Open `tests/test_mcp_authz.py`. "Two MCP servers over the same service layer as
the web app. The security property that matters: a citizen can only see their
own applications and can never call an admin tool." Run:
```
python -m pytest tests/test_mcp_authz.py -q
```
Optionally show the live handshake: start the stack, hit `/account/mcp-token`
logged in, then call the citizen MCP with that token and show the admin server
rejecting it.

## 5. Evals dashboard (5:00–5:40)
Browser → `/evals`. "A public, read-only evaluation dashboard — two layers. Ten
agent scenarios drive the running system over the real MCP protocol — applying
with an Assamese name, a wrong DOB, an under-60, a duplicate, a bad OTP, an IDOR
attempt, prompt-injection in a field, a citizen token hitting admin tools, an
admin approving — each scored pass/fail with the actual tool-call trace and a
saved transcript. Below that, the nine service-layer unit checks. All with the
git SHA and run time. This is how anyone verifies the system still behaves, not
just that tests exist."

## 6. Load test (5:40–6:40)
Open `LOAD_TEST.md`. "I reproduced the month-end outage with Locust against the
inherited build — 2.06% of requests failed with Postgres' 'too many clients
already'. Same load against the fixed build: zero errors, 41% more throughput,
DB connections bounded at ~40 instead of hitting the 100 cap. Real numbers,
reproducible."

## 7. Deploy & close (6:40–7:30)
Show `docker-compose.yml` (restart, healthchecks, Caddy HTTPS, Postgres tuning)
and `/healthz` returning the git SHA. "It deploys on a 1 GB free VM: Caddy gets
HTTPS automatically via sslip.io, the app migrates and runs the deemed-approval
catch-up on start, cron runs it nightly, and `scripts/smoke_test.sh` verifies a
live deploy. Everything is on `main`, built test-first, and documented."

End on `AI_USAGE.md`: "And I've written up where the AI was wrong and how I
caught it — including a scraping claim I disproved — because that's what makes
the rest trustworthy."
