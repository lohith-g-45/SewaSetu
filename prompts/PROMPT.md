# Sewa Setu — Build for Bharat Fellowship 2027 take-home

You are my senior engineer and pair: backend, security, QA and DevOps. I am applying alone
for the Build for Bharat Fellowship 2027 (AI track). The handout ZIP (`sewasetu-handout.zip`)
is attached. Work in a git repo from the first minute. I will review at the checkpoints below.

## 0. Sources of truth, in priority order

1. `BRIEF.md` in the ZIP.
2. The DC's audio briefing `dc-briefing.mp3` (3 min 15 s). Transcript below, produced with
   Whisper (small.en). A few words are uncertain and marked [?]. If you can, re-transcribe the
   mp3 yourself to double-check. Never invent what the DC said.

   > Namaste. I am the Deputy Commissioner in charge of Seva Setu, the IT platform for old age
   > pension. So, you are the one they have sent from the Build for Bharat Fellowship? Good.
   > Sit. Sit. You will have to forgive me. I do not have a file to hand you. The vendor who
   > built the Seva Setu portal, their contract ended and now nobody picks up the phone.
   > Documentation? I do not think we ever got any. So let me just tell you what's landed on
   > my desk this past week, and whatever else comes to mind.
   >
   > First, an old man walked two hours from his village just to show me his acknowledgement
   > slip, and where his name should be in Assamese it shows four question marks. Four. He
   > swears he typed it correctly, and I believe him, because he is not the first. Others tell
   > me their names come out cut in half, but they swear they typed it in full before
   > submitting.
   >
   > Then there's my help desk [?], overflowing, people writing in, begging us to cancel their
   > application, because they made one small mistake, realized it only after submitting, and
   > then found there is no way to fix it. No way to go back. We [get] delete requests [?] and
   > then they submit again.
   >
   > Now, before you look at the machine, you need to understand the law. There is the Right
   > to Public Services Act. We call it "RTPS". It promises every citizen a decision within a
   > set number of days. And if we stay silent past that window, if we just sit on it, the
   > application is deemed approved. The law says "yes" on our behalf, and that pension
   > becomes the person's right. For this scheme, that window is 15 days. For years, the
   > overdue files used to clear themselves overnight, the moment they crossed the line. Then,
   > around Holi, it just stopped. Now files the Act says should be auto-approved are sitting
   > for months, and the appellate officer has started asking me why. I am going to be in
   > trouble over this one.
   >
   > And another thing: every month, the two or three days before the disbursement deadline,
   > the whole site crawls to a halt. My staff just shrug: "Server slow down hai, sir." It
   > recovers, of course. The day after it stops mattering. See what is going on there.
   >
   > One more, and I do not know what to make of it. Mira, my assistant, she says there is a
   > rumour going around that the moment you apply on the portal, you start getting phone
   > calls, salesmen, people turning up at your door trying to sell you things. Now how on
   > earth would that happen?
   >
   > And lastly, I keep hearing the new digital form [?] just is not friendly. Some people say
   > they are perfectly eligible but simply cannot get through it. There are even fellows in
   > the bazaar now who'll fill it out for you, for a fee, because only they have figured out
   > how it works. I would like to dismiss it as teething trouble, people always complain,
   > but, well, who knows. We can always do better. Have a look at that too.
   >
   > Here, let me give you the rules so you have them. The pension is for residents 60 years
   > of age and above, on the date they apply. One application per person. The deadline for
   > the department is 15 days, after which deemed approval kicks in, and an untouched file
   > must actually be shown as approved to the citizen. And the application window closes at
   > midnight, India Standard Time.
   >
   > Come back to me once you have fixed what you can. Do not send me a report. Record me a
   > short video, your face and your screen, and tell me the 5 things you fixed that matter
   > most to these people, in order, and why. And, just as important, what you saw and chose
   > to leave alone.

   **What the DC's complaints point to (verify each against code, data and logs):**
   - "Four question marks" for Assamese names → the PDF font can't render Indic script
     (Helvetica). "Cut in half" → byte-level truncation in `sanitize()`.
   - "No way to fix a mistake" → there is no edit/withdraw flow, and the duplicate rule blocks
     re-applying. Consider a safe "correct or withdraw my PENDING application" flow (OTP-
     verified, audited, only before a decision) instead of manual DB deletes.
   - "Stopped around Holi" (March 2026) → the deemed-approval cron broke when the config was
     consolidated (CR-2026-031). Also check that the citizen status page actually *shows*
     DEEMED_APPROVED as approved.
   - "Crawls before the disbursement deadline" → month-end DB connection exhaustion on
     `/declaration`.
   - "Salesmen calling after you apply" → PII leak: unauthenticated `/ack/<id>.pdf` and
     `/application/<id>` enumeration (the nginx log shows sequential scraping). Possibly also
     the open `/__gateway/` SMS console showing mobiles. Investigate who scraped and how much.
   - "Form not friendly; bazaar middlemen" → cryptic errors (`ERR_VAL_47`, "Something went
     wrong"), a 5-minute session timeout, the DD/MM vs MM/DD date bug, and a strict 100 KB
     upload limit.
   - Rules to enforce exactly: age ≥ 60 **on the date of application**; one application per
     person; 15-day SLA → deemed approval, visible to the citizen; the window closes at
     **midnight IST**. Note the code uses naive `datetime.now()` and the container runs in UTC,
     so the deadline and SLA are off by 5 h 30 m. Also check `23:59` vs midnight.
   - The DC wants a video, not a report: the top 5 fixes in order, why, and what I chose to
     leave alone.
3. The application form, which asks for things BRIEF.md does not mention. The assignment's
   title is **"Seva Setu, agent-ready"**: help the IAS officer re-imagine the service in an
   agentic world. The form requires all of these:
   - **Seva Setu Portal URL**: my hosted, fixed portal.
   - **Public MCP endpoint for Citizens**: "Our agent should be able to directly connect to the MCP."
   - **Public MCP endpoint for Administrators**: the same, for staff.
   - **Eval dashboard URL**: "where you've prepared the evals for the project".
   - A private GitHub repo with full history (not squashed), shared read-only with `harshnisar`.
   - A zip of the repo including `.git` (max 100 MB; exclude `seed/seed.sql` and the log archive).
   - A Loom to the DC, 3 minutes maximum, face + screen showing the fixed portal/demo.
   - Admin credentials for the assessor.
   - The deployment stays up until they email me, up to ~30 days. An automated assessor
     will exercise it.

If any of these conflict with each other, STOP and tell me.

So the job has two halves, and both are mandatory:
- **A. Fix the inherited portal** exactly as BRIEF.md describes.
- **B. Make it agent-ready**: two public MCP servers (citizen and admin) on top of the
  *fixed* business logic, plus evals and a public eval dashboard.

Do NOT build a chatbot UI, RAG, a vector DB, microservices or Kubernetes. The MCP servers
are thin, secure tool layers over the same service functions the web portal uses.

## 1. How the assessor scores this (from BRIEF.md; design for it)

An automated probe may hit the live URL at any time, more than once. It checks:
- **Liveness.**
- **Security**: reading other citizens' data, injection, default/leaked credentials,
  acting as staff without authority.
- **Data integrity**: submits an application (marked with a probe token) with an
  Indian-language name and reads it back.
- **Citizen journeys**: confused, non-ideal users fill the form; it reads the error messages.
- **Load**: replays a month-end spike.
- **Repository**: tests fail before each fix and pass after; the deployment matches the code.
- **The data**: logs in as pre-existing citizens and checks their records are correct *now*.

Rules that follow from this:
- "More fixes are not better fixes." I must present a **top 5 ranked by citizen impact,
  with reasons**. Fix other real issues too, but the top 5 must be rock-solid and clearly ranked.
- Each fix: commit a failing test FIRST, then the fix in a later commit. Verify by checking
  out the test commit and showing that it fails. Keep a table of (test commit, fix commit).
- Everything claimed must be true at the URL. Keep the deployed version equal to `main`
  (show the git SHA at `/healthz`).
- **Do not break what the probe needs:**
  - Keep `/__gateway/` working. The probe reads OTPs there.
  - Keep the admin panel working.
  - Keep the citizen flow automatable: no external CAPTCHA services.
  - Rate limits must not block a month-end spike of legitimate traffic. Limit per
    mobile/per IP for OTP abuse, not globally.
- **Do not delete or alter existing citizen records** except where a fix requires it.
  Every data repair is a reviewed, idempotent migration script with before/after counts,
  committed and documented. Never wipe and re-seed the production DB.

## 2. Evidence I already found (VERIFY every item yourself; reproduce, don't trust)

From reading the handout:
- **Deemed approval is dead.** `scripts/deemed_approval.py` reads `config/settings.ini`, but
  config was consolidated into `config/app.ini` in March 2026 (CR-2026-031). `cron.log` ends
  in `FileNotFoundError`. About 4,100 PENDING applications in the seed are past the 15-day
  RTPS SLA. Once fixed, decide (and document) how the backlog is processed. The rule:
  pending past the SLA stands approved; set the correct `decided_at`/`decided_by`; send SMS.
  Make the job idempotent, test SLA boundaries, and make it run after restarts. Check whether
  the past "approved at 02:00 by admin" rows are mislabelled deemed approvals; report it,
  don't silently rewrite.
- **Month-end outage.** About 13.7k `/declaration` requests failed with 500/504.
  `too many clients already`. A new psycopg2 connection is opened per request. The
  acknowledgment PDF (with a 2,000-iteration "decorative border" loop) is generated while
  the connection is held. Fix the root cause (pooling, release the connection before slow
  work, cheaper PDF). Don't just raise `max_connections`. Prove it with a load test before
  and after.
- **Names are corrupted.** `sanitize()` slices UTF-8 *bytes* to 20. About 300 Assamese/Bengali
  names in the seed are cut mid-name, and about 195 Latin names are cut at 20 characters.
  Fix it for new data: character-based, sensible limit, DB column fits. The PDF uses
  Helvetica, which can't render Indic text (it prints "?"), so embed a Unicode font (e.g.
  Noto Sans Bengali/Devanagari). For existing truncated records, investigate whether the true
  values are recoverable from any provided source. If they're not, do not invent names.
  Flag them for re-verification and document it.
- **DOB ambiguity.** The form says DD/MM/YYYY, but the parser tries `%m/%d/%Y` FIRST. Any day
  ≤12 is silently swapped, which gives the wrong age, wrong eligibility, and a wrong
  password (password = DOB). Fix it. Investigate whether existing records were affected and
  whether this is detectable/repairable. Be careful and evidence-based.
- **IDOR.** `/application/<id>` only checks "logged in", and `/ack/<id>.pdf` has NO auth at
  all, so anyone can enumerate ~100k citizens' bank details. The nginx log shows sequential
  probing of `/application/<n>`.
- **Admin privilege escalation.** `/admin/approve` and `/admin/reject` check `logged_in`,
  not `admin`, so any citizen can approve. They also don't set `decided_by`.
- **SQL injection** in `/status/reset` (string-formatted SQL). Audit the whole repo for
  others.
- **Leaked/default credentials.** Admin `admin/sewasetu@123` is hardcoded. Flask
  `secret_key` and the DB password are in the repo. Move them to env vars, rotate them, and
  add `.env.example`.
- **Weak citizen auth.** Password = DOB (DDMMYYYY), unsalted SHA-256. Reset sets it back to
  DOB. The CAPTCHA is generated but never checked. OTPs have no attempt limit (6-digit
  brute force), no single-use, and no send rate limit.
- **Uploads.** Extension-only check. The user-controlled filename goes into the path
  (traversal). Check magic bytes and size, and store under a generated name.
- **Duplicates and collisions.** SELECT-then-INSERT duplicate check (race). There is no
  unique constraint on mobile/application_no, and `random.randint` app numbers can collide.
- **Hostile UX for elderly citizens.** Errors like "Something went wrong" and `ERR_VAL_47`.
  The session lifetime is 300 s across a multi-step form. Messages should say what's wrong
  and how to fix it (consider Hindi/Assamese plus English).

Also review the logs (`nginx-access.log.gz`, `sewasetu-app.log.gz`, `cron.log`) for anything
I missed. Then rank by **citizen impact** (who is harmed, how many, how badly, and whether
it's reversible), not by technical neatness.

## 3. Part B — Agent-ready Sewa Setu (MCP + evals)

**Shared rule:** the MCP tools call the SAME service-layer functions as the web routes.
Refactor `app.py` into a small service layer first, so validation, authorization, Unicode
handling and deemed-approval logic exist once.

**Citizen MCP** (public, streamable HTTP, e.g. `https://<host>/mcp/citizen`). Suggested tools
(confirm against the DC transcript):
- `scheme_info` and `check_eligibility` (no PII stored)
- `request_otp(mobile)` and `verify_otp(mobile, otp)`, which return a short-lived
  citizen-scoped token
- `start_application` / `submit_application`, with the same validation and messages as the web
- `get_my_application_status` and `get_my_acknowledgment`
- Every PII tool requires the token, and a token only ever sees its own mobile's records.
  Write tests that citizen A cannot read B through MCP.

**Admin MCP** (public, e.g. `https://<host>/mcp/admin`). Auth: bearer token or OAuth, with
credentials handed to the assessor. Tools:
- `dashboard_summary` (counts, SLA breaches by block)
- `list_applications(status, block, page)` and `get_application(id)`
- `approve_application(id, reason)` and `reject_application(id, reason)`, which record
  `decided_by` and keep an audit log
- `run_deemed_approval(dry_run)`
- No unauthenticated access. Citizen tokens are rejected with 403.

Both: use the official MCP Python SDK. Validate inputs, apply rate limits, return
plain-language errors and no stack traces. Test them with MCP Inspector and a real MCP
client (Claude Desktop/Claude Code). Document the exact connection config in README.

**Evals** (`evals/`):
- Scripted scenarios run an LLM agent (or a deterministic harness, plus an optional LLM run)
  against both MCP servers.
- Cover the happy path, confused users (wrong DOB format, Indic name, under-60, duplicate
  mobile, expired OTP), and adversarial cases (prompt-injection in name fields, asking for
  someone else's record, a citizen trying admin tools, SQL-ish inputs).
- Record pass/fail, tool-call traces, and latency.
- **Eval dashboard:** a public read-only page (e.g. `/evals`) showing the latest run: scenarios,
  pass rate, failures with traces, timestamp and git SHA.
- Report real numbers only. Never fabricate results.

## 4. Deployment

- I have no budget, so hosting must be free. My plan is a free-tier VM (Oracle Cloud
  Always Free, or Azure for Students credit), which needs to stay up ~30 days. When we reach
  this phase, walk me step by step through creating the VM, opening ports 80/443, and SSH
  setup. Keep the stack small enough for a 1 GB RAM VM if needed (tune Postgres and
  gunicorn, add swap). Do NOT use hosts that sleep idle services or expire free databases
  within 30 days. If no VM is possible, fall back to a tunnel (Cloudflare Tunnel) from a
  machine I can keep on, and explain the risk.
- Use docker compose (app + postgres + scheduler + smsgw), restored from `seed/seed.sql`.
  Put a reverse proxy (Caddy) in front with automatic HTTPS on a free hostname such as
  `<ip>.sslip.io`, so MCP clients can connect over HTTPS.
- Only one public port pair (80/443). `/__gateway/` stays reachable through the app. Postgres
  is never exposed.
- Use `restart: unless-stopped`, healthchecks, and volumes so the DB and uploads survive
  restarts. Also have the deemed-approval job catch up on startup.
- Verify after a full `docker compose down && up` and a VM reboot. Run a smoke test script
  against the public URL covering the portal, both MCPs, `/evals`, and admin login.

## 5. Repo and documentation (keep it lean; the assessor values judgement, not volume)

- `README.md`: what it is, how to run, URLs, MCP connection config, assessor credentials
  placeholder (I fill the real ones into the form only).
- `INVESTIGATION.md`: evidence → root cause → fix → test for each finding, the **ranked top 5
  with reasons**, and "what I chose NOT to do and why".
- `SECURITY.md`: a short threat model and the fixes.
- `LOAD_TEST.md`: method (k6 or Locust replaying a month-end shape derived from the nginx
  log), before/after numbers, and connection counts. Real results only.
- `DATA_REPAIRS.md`: each migration, why it was required, and before/after counts.
- `AI_USAGE.md` plus commit the agent config/prompts (`CLAUDE.md`, `prompts/`). BRIEF.md says
  "you will be asked what your tools got wrong", so log real instances as they happen.
- `LOOM_SCRIPT.md`: ≤3-minute script: what the evidence showed → top 5 ranked with reasons
  → what I chose not to do → quick demo (portal, admin, MCP, evals).
- `scripts/make_submission_zip.sh`: zips the repo with `.git`, excludes seed/logs, and
  checks it's < 100 MB.
- Commit history: an initial import of the untouched handout first, then small real commits
  (`test: …` before `fix: …`). Never squash. Never commit secrets.

## 6. Work plan with checkpoints (stop and wait for me at each ⏸)

1. Extract the ZIP and read everything, including the logs. Run the untouched system locally
   (`docker compose up --build`). Make the initial commit. ⏸ Report: architecture, user
   journeys, DB, log evidence, verified/unverified findings from §2, any new findings, and a
   proposed ranked top 5.
2. Set up the test harness (pytest against a disposable Postgres with a seed sample). Write
   failing tests for the top 5 and commit them. ⏸
3. Fix the top 5, one commit each, tests green. Then the other security/reliability fixes,
   same test-first pattern. Then data-repair migrations. ⏸
4. Service-layer refactor (if not already done), then the citizen MCP and admin MCP with
   authz tests. ⏸
5. Evals and the eval dashboard. ⏸
6. Load test before/after. ⏸
7. Deploy to my VPS, restart drills, public smoke test. ⏸
8. Docs, Loom script, submission zip, and a final audit against every item in §0 and §1,
   with the live URLs listed. ⏸

At each checkpoint keep it short: what you found (with evidence), what you changed, how it's
tested, and what you need from me.

Start with step 1 now. Don't modify code until I approve the step-1 report.
