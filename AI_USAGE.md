# AI Usage

This project was built with heavy use of an AI coding agent (Claude). This
document is honest about how it was used and, importantly, where the AI was
**wrong** and how that was caught — because "AI wrote it" is only trustworthy if
the mistakes are surfaced, not hidden.

## How AI was used

- **Investigation**: reading the inherited code, logs and seed data, and drafting
  the step-1 report. Every claim was checked against the running system or the
  data before it went in.
- **Test-first implementation**: writing the failing test, then the fix, for each
  finding. The human-reviewed git history (red commit → green commit) is the
  record.
- **Data analysis**: measuring the real backlog and name-corruption counts on a
  fresh copy of the seed, and writing the idempotent repair migrations.
- **MCP servers, evals, load test, deploy files, and these docs.**

The AI did not have authority to make irreversible decisions: production data
repairs were dry-run-first with counts reported, deployment was left for the
human's VM, and every autonomous judgement call is logged in `docs/DECISIONS.md`.

## Where the AI was wrong (caught and corrected)

### 1. The "sequential IDs → scraping" claim — disproved
An early hypothesis (and a plausible reading of the brief's fraud report) was
that application IDs were sequential, so an attacker could walk `/application/1`,
`/2`, `/3`… and scrape every record. **This was false.** Checking the seed, the
IDs are effectively random, not a dense sequence. The real vulnerability was the
**missing authorization** (IDOR), not predictable IDs — so the fix is ownership
checks, not "obfuscate the IDs". Reporting the wrong root cause would have led to
security theatre (e.g. UUIDs) while leaving the actual hole open.

### 2. Test-first that didn't actually prove the bug — caught in review
The top-5 fixes were committed test-first, but at several of the *test* commits
(#1, #3, #4, #5, plus admin-authz and withdraw) the new tests failed only with
`ImportError`/`ModuleNotFoundError` — because the function under test didn't
exist yet. That proves the test references a missing symbol, **not** that the
inherited code had the bug. A few others (duplicates, timezone, UX) even put the
test and fix in one commit. The human reviewer caught this. The fix: a
**black-box** regression suite (`tests/blackbox/`) that uses only HTTP routes and
DB columns present in *both* code bases, and `scripts/verify_against_inherited.sh`
which runs it against the untouched inherited commit (must FAIL) and `main` (must
PASS), with the raw output saved to `docs/verification/`. That is what actually
proves each bug was real. Lesson: "the test is red" is not enough — it must be
red *for the right reason*.

### 3. MCP SDK API assumption — wrong version shape
The first attempt used `mcp.server.fastmcp.FastMCP`. The installed SDK is MCP
2.x, where that was renamed to `MCPServer` with a changed API. Caught at import;
switched to the 2.x API (`MCPServer`, `Context.headers`, `streamable_http_app`).

### 4. Streamable-HTTP routing — silent 404
Mounting the MCP apps at `/mcp/citizen` initially returned "Not Found" on the
MCP `initialize` call. The cause was the mount/inner-path interaction; the
canonical endpoint needs a trailing slash (`/mcp/citizen/`). Found by running a
real MCP client against the server rather than assuming it worked.

### 5. The "fixed" app still failed the load test — not reported as a win
The first load-test run of the fixed app still produced **69 errors (0.52%)**.
Rather than present that as success, the logs were read: psycopg2's
`ThreadedConnectionPool` was raising `trying to put unkeyed connection` under
heavy churn when threads over-subscribe the pool. The fix (a `put_db` that
tolerates the bookkeeping error, plus a `get_db` that queues) was added
test-first, and only then did the load test show **0 errors**. The numbers in
`docs/LOAD_TEST.md` are from that corrected run.

### 6. Connection-exhaustion mechanism — initially mis-modelled
The first mental model was "sync workers hold one connection each, so you'd need
100+ workers to exhaust Postgres". That's incomplete: the exhaustion shows up
with **threaded** workers (many concurrent requests per process, each opening a
connection in the inherited code). The load test was built with threaded workers
to reproduce the real failure (`FATAL: sorry, too many clients already`) rather
than a strawman.

### 7. MCP tools masked their own error messages — caught by the agent evals
When the evals were rebuilt to drive the system over the real MCP protocol, the
"wrong DOB / under-60 / duplicate / bad OTP" scenarios all came back as a generic
`Error executing tool submit_application` instead of the real reason. The MCP SDK
only forwards a deliberate `ToolError` message to the caller; every other
exception is masked. Our citizen tools were raising `OtpError`/`SubmissionError`,
so an agent (or a citizen applying through one) got no actionable message. Fixed
by translating those deliberate, user-facing exceptions into `ToolError` at the
MCP boundary (`mcp_server._guard`), leaving genuine bugs masked on purpose. This
was only visible because the evals talk to the running server, not in-process
stubs — the earlier in-process checks would have passed regardless.

### 8. The evals and smoke test missed a production-only failure — human caught it live
After deploy, **both MCP endpoints returned HTTP 421 "Invalid Host header" for
every external request**, so no agent could connect. Cause: the MCP SDK's
`streamable_http_app` defaults to `host=127.0.0.1`, which auto-enables
DNS-rebinding protection allowing *localhost only*; behind Caddy the `Host` is
the real domain, so it was rejected before auth. The AI-built evals passed
because they ran on localhost (allowed), and `smoke_test.sh` actively hid it —
it treated *any* non-200, including 421, as "rejects unauthenticated". A human
checking the live deployment found the 421.

This was an AI blind spot: the tests asserted behaviour only in the environment
the AI could run them in. Fixed test-first (`tests/test_mcp_host_header.py`
reproduces the 421 with the deployment's own Host), then: explicit
`TransportSecuritySettings` built from `SITE_ADDRESS` (protection stays ON, a
forged Host is still 421'd); `smoke_test.sh` now does a real MCP `initialize`
and treats 421 as a hard FAIL; and the evals are documented to run against the
live public URL, which is the only run that would have caught it.

## Verification discipline

- Data-repair counts were measured, not estimated, and re-checked for
  idempotency (a second run is a no-op).
- The MCP authorization boundary was tested both at the logic layer and
  end-to-end over HTTP with a real MCP client.
- The agent evals (`/evals`) drive the running system over the real MCP
  protocol and save the actual tool-call traces and transcripts, so each
  pass/fail is backed by a recorded run, not an assertion in a vacuum.
- Load-test numbers come from a reproducible Locust run with DB connections
  sampled from `pg_stat_activity`.
- Nothing here claims "done" without a test, a measurement, or a trace behind it.
