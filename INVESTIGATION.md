# Sewa Setu — Step 1 investigation report

Repo: `lohith-g-45/SewaSetu` (branch `main`). Investigated at commit `f77200e`.
No application code has been changed. The handout is already committed untouched
(`de92004`), and `prompts/PROMPT.md` is already present (`f77200e`), so nothing
needed importing. Everything below was reproduced on a locally running copy of
the stack (`docker compose up`), with the real `seed.sql` loaded.

> Method note: in this cloud sandbox the Debian apt mirror is blocked by egress
> policy, so I built the images with a local-only override (offline Python
> wheels, and I skipped the `cron` OS package since the scheduler isn't needed
> to investigate). The inherited `Dockerfile`/`docker-compose.yml` are unchanged
> and build normally on an ordinary network / the target VM.

---

## 1. Architecture

- **Single Flask app** (`app/app.py`, ~620 lines) served by gunicorn (4 sync
  workers, 30s timeout). Server-rendered Jinja templates. No JS framework.
- **Postgres 15**, schema in `app/schema.sql`, data in `seed/seed.sql`.
- **Fake SMS gateway** (`smsgw/`), internal-only, reverse-proxied by the app at
  `/__gateway/`. OTPs are read back from `/__gateway/api/messages?to=<mobile>`.
- **Scheduler**: a cron container runs `app/scripts/deemed_approval.py` nightly
  at 02:00.
- **Config**: `app/config/app.ini` (DB creds, Flask `secret_key`, SMS URL, OTP
  validity, deadline, min age, SLA days) — **committed to the repo**.
- Container timezone is **UTC**; stored timestamps look like **IST** wall-clock.

## 2. User journeys

- **Apply**: `/apply` (mobile + math captcha) → OTP → `/verify` → `/form/1..3`
  (personal / address / bank) → `/upload` (age proof) → `/declaration` → submit.
  On submit: row inserted `PENDING`, a `portal_users` account is created with
  **password = date of birth (DDMMYYYY)**, an acknowledgment PDF is generated,
  confirmation SMS sent.
- **Citizen status**: `/status` login (mobile + DOB password) → `/application/<id>`
  → `/ack/<id>.pdf`. Password reset at `/status/reset` sets password back to DOB.
- **Admin**: `/admin` login → dashboard (counts, SLA breaches, pending by block)
  → list → view → approve/reject.

## 3. Data (seed.sql, as loaded)

| | |
|---|---|
| applications | **100,002** (ids 1–100002) |
| portal_users | 100,002 |
| otps | 0 |
| submitted_at range | 2025-07-01 … 2026-10-10 |

Status breakdown: **APPROVED 79,128 · DEEMED_APPROVED 9,000 · REJECTED 7,000 ·
PENDING 4,874**.
`decided_by`: admin→APPROVED 79,128, RTPS-AUTO→DEEMED_APPROVED 9,000,
admin→REJECTED 7,000, PENDING blank 4,874.

**Signal worth flagging (don't rewrite):** *every* decision — all 86,128 "admin"
rows and all 9,000 auto rows — is timestamped at **exactly 02:00**, with a uniform
2–14 day spread. Real officers don't approve 86k files at 2am. The historical
"admin" approvals look like a batch job mislabelled `decided_by='admin'`, not
interactive review. Reporting it per the brief; not touching it.

## 4. Findings — verified against code, data and the running app

### A. Deemed approval is dead → eligible pensions withheld  **[verified]**
- `scripts/deemed_approval.py` reads `config/settings.ini`; config was
  consolidated into `config/app.ini` (CR-2026-031). `cron.log` ends in **108
  repeated `FileNotFoundError: .../settings.ini`**.
- cron.log shows nightly auto-approvals running up to **2026-03-14**, then only
  errors. In the seed, the most recent `RTPS-AUTO` decision is **2026-02-27**.
  *(Log and data disagree on the exact break date — consistent with the config
  change breaking the job around late Feb/mid-March; exact date to confirm, not
  overclaimed.)*
- **~4,520 PENDING applications are now past the 15-day SLA** (4,100 as of the
  dump date 2026-09-30) — citizens the RTPS Act already says are approved.
- Also: the citizen status page just prints the raw status string
  `DEEMED_APPROVED`; the brief wants it shown to the citizen *as approved*.

### B. PII exposure / IDOR → ~100k citizens' bank details  **[verified live]**
- `/ack/<id>.pdf` has **no authentication**. Confirmed: anonymous
  `GET /ack/2.pdf` → **200**, PDF contains a real citizen's **bank account + IFSC
  + mobile**. ~100k acknowledgments enumerable by anyone.
- `/application/<id>` checks only `logged_in`, not ownership — **any** logged-in
  citizen can read **any** application (bank details included).
- **Correction to a prior:** the brief says the nginx log shows *sequential*
  scraping of `/application/<n>`. I checked — the requested IDs are **random, not
  sequential** (50,048 distinct ids, ~50% increasing, no runs of ≥5 consecutive),
  and `/ack` shows no scraping pattern either. The vulnerability is real and
  critical, but **the log does not evidence that mass scraping already happened**.
  I'd present the "salesmen calling" rumour as *enabled and plausible*, not proven.

### C. Name corruption + Indic PDF → wrong names, "????" on the slip  **[verified live]**
- `sanitize()` slices **UTF-8 bytes** to 20. Confirmed: I submitted
  `প্ৰণৱ কুমাৰ বৰদলৈ` (47 bytes); it stored `প্ৰণৱ ক` (19 bytes), cut mid-character.
- In the seed: **~300 Assamese/Bengali names** truncated mid-character, **195
  Latin names** cut at exactly 20 chars (e.g. `Padmeswari Choudhury`), plus **60
  double-mojibake rows** (a cp1252 misread re-encoded as UTF-8).
- PDF uses **Helvetica**, which can't render Indic script → prints `?` (the DC's
  "four question marks"). Fix needs a Unicode font (Noto Sans Bengali/Devanagari).
- **Recoverability:** the original full names are **not** present in any provided
  log (no non-ASCII in nginx/app logs). Truncated names are **not recoverable** →
  flag for re-verification, do not invent. The 60 mojibake rows are partly
  decodable but risky.

### D. Month-end outage → ~13.7k failed submissions at crunch time  **[verified]**
- App log: **13,759 `OperationalError: too many clients already`**, all on days
  **28–31** of each month. `/declaration` POSTs: **6,886 → 500, 6,873 → 504**.
- Response times (from nginx `rt=`): normal days p50 **2.6s**; month-end p50
  **12s**, 500s at ~20s, 504s at **30s** (gunicorn timeout).
- Root cause (code): a **new psycopg2 connection per request, no pool**; the
  acknowledgment PDF — with a **2,000-iteration decorative-border loop** — is
  generated **while the DB connection is held**. 4 workers × per-request
  connections exhausts Postgres' default `max_connections`. Fix = pooling +
  release connection before slow work + cheaper PDF (not just raising the limit).

### E. DOB day/month swap → wrong age, wrong password  **[verified live]**
- The parser tries `%m/%d/%Y` **first**. Confirmed: I typed `05/03/1960`
  (5 March, DD/MM); it stored **1960-05-03** (3 May).
- Any DOB with day ≤ 12 is silently swappable (**39,292** rows in seed qualify;
  day-of-month is uniform so individual rows can't be proven swapped from data).
- **~489** rows sit where a swap flips the ≥60 eligibility decision. **3,382**
  applicants are under 60 at submission yet were accepted (2,758 APPROVED, 329
  DEEMED, 219 REJECTED, 76 PENDING).
- Because **password = DOB**, a swapped date also means the citizen's
  status-portal password is not what they think → locked out of their own case.

### Also critical (security) — fixed too, ranking is your call
- **Privilege escalation [verified live]:** `/admin/approve` & `/admin/reject`
  check `logged_in`, not `admin`. A logged-in **citizen approved another
  citizen's application** in my test (I reverted the row); `decided_by` is left
  blank by the route.
- **SQL injection [verified live]:** `/status/reset` builds SQL by string
  formatting. `mobile=9')--` → 500 syntax error with the query echoed in logs.
  (I audited the rest of the app — all other queries are parameterised.)
- **Default/leaked credentials:** `admin/sewasetu@123` hardcoded; Flask
  `secret_key` and DB password committed in `config/app.ini`.
- **Weak auth:** unsalted SHA-256 of DOB; captcha generated but **never checked**
  (confirmed: a wrong captcha was accepted); OTP has no attempt limit, no
  single-use, no send rate limit (6-digit brute-forceable).
- **Uploads:** extension-only check; **100 KB** PDF-only limit in code while the
  UI promises "JPG or PDF, 5 MB"; user-controlled filename flows into the save
  path (traversal); no magic-byte check.
- **Race/collisions:** SELECT-then-INSERT duplicate check (TOCTOU); no unique
  constraint on mobile or application_no; `random.randint` app numbers can collide.
- **Timezone/deadline:** naive `datetime.now()` + UTC container. "Midnight IST"
  should be 2026-10-30 18:30 UTC; code closes at `2026-10-31 23:59` treated as
  UTC (≈29.5h late, and 23:59 ≠ midnight). SLA math mixes UTC-now with IST
  timestamps (~5.5h skew).
- **Dead links:** `/rti`, `/grievance`, `/contact`, `/downloads/*` all 404
  (4,800+ hits each in the log — citizens clicking links that go nowhere).

## 5. Proposed top 5, ranked by citizen impact

1. **Deemed approval dead (A)** — ~4,520 of the poorest, oldest citizens are
   denied a pension the law already granted. Ongoing, compounding, hard to undo.
2. **PII / IDOR (B)** — ~100k citizens' bank details exposed with no/weak auth;
   irreversible once copied; this is the plausible source of the "salesmen" fraud.
3. **Name corruption + Indic PDF (C)** — ~500 citizens' legal names stored wrong
   and shown as `????`; breaks the data-integrity check and citizens' proof of ID.
4. **Month-end outage (D)** — ~13.7k submissions fail exactly when it matters;
   elderly who travelled to a centre are turned away. Recurring and systemic.
5. **DOB swap (E)** — silent wrong age/eligibility near the boundary, and locks
   people out of their own status account. Widespread and invisible to the user.

Privilege escalation and SQLi are security-critical and I'll fix them regardless;
they rank just below the five above *on citizen impact*, but if you'd rather lead
the DC with "anyone could approve a pension," say so and I'll reorder.

## 6. What I'd choose to leave alone (for the DC's "what you didn't do")
- Not rewriting the 86,128 historical 02:00 "admin" decisions — flagged as
  probably-mislabelled, but altering production decisions needs your call.
- Not inventing/guessing the ~300 unrecoverable truncated names — flag for
  re-verification instead.
- No chatbot/RAG/microservices/k8s (explicitly out of scope).

## 7. What I need from you (checkpoint ⏸)
1. **Approve the ranked top 5** above, or reorder it.
2. Confirm I should proceed to **step 2**: a pytest harness against a disposable
   Postgres, with a **failing test committed first** for each of the top 5.
3. One decision for later (step 3): how to process the ~4,520 overdue PENDING
   backlog once the job is fixed — I'll propose an idempotent, audited migration
   (set DEEMED_APPROVED with correct decided_at/decided_by + SMS) for your review.

No code will change until you approve.
