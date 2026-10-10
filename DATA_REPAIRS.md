# Data Repairs

Two production-data repairs were needed to undo damage caused by the inherited
bugs. Both are implemented as **idempotent, audited migrations** in
`app/scripts/repair_data.py` (which calls `services.run_deemed_approval` and
`services.repair_names`). Nothing is wiped or re-seeded; every change is either
back-dated to the moment it legally occurred or recorded in `audit_log`, and is
reversible by inspection.

**Always run the dry-run first:**

```bash
python app/scripts/repair_data.py --dry-run   # reports counts, writes nothing
python app/scripts/repair_data.py             # applies
```

All numbers below were measured on a fresh, untouched copy of the production
seed (`seed/seed.sql`, 100,002 applications) loaded into a scratch database,
`schema.sql` + `app/migrations/*` applied, then the repair run. Re-running the
repair is a no-op (proven below), confirming idempotency.

---

## Repair 1 — Deemed-approval backlog (top-5 finding #1)

Under the RTPS Act a PENDING application older than the 15-day SLA stands
**deemed approved**. The nightly job had been dead for months (it crashed on a
missing config file), so a large backlog of overdue applications was stuck in
PENDING with citizens receiving nothing.

### What the repair does
- Selects PENDING applications whose SLA (submitted_at + 15 days, IST) has
  expired.
- **Eligibility-guarded:** an overdue applicant who was under 60 on the
  application date is **not** deemed-approved (they were never eligible). These
  are *flagged* for the DC to review, never auto-approved.
- For each eligible row: `status = DEEMED_APPROVED`,
  `decided_at = submitted_at + 15 days` (the date approval *legally* occurred,
  **not** the time this catch-up job ran), `decided_by = 'RTPS-AUTO'`.
- Writes exactly **one `audit_log` row per change** and sends one SMS per
  approved applicant.
- Idempotent: a second run approves nothing (rows are no longer PENDING).

### Counts (fresh seed)

| Metric | Before | After |
|---|---:|---:|
| PENDING applications | 4,874 | 417 |
| DEEMED_APPROVED (total) | 9,000 | 13,457 |
| — newly deemed by this repair | — | 4,457 |
| `audit_log` rows written | 0 | 4,457 |

Of the 4,874 PENDING: **4,457** were overdue **and** eligible → deemed-approved;
**73** were overdue but **under 60** → flagged, left PENDING, **not** approved;
the remaining **344** were still within SLA → untouched.

### Verification performed
- All 4,457 newly-deemed rows have `decided_at = submitted_at + 15 days`
  exactly (0 exceptions); 0 of them are under 60.
- Dry-run wrote nothing (audit rows stayed 0, status counts unchanged).
- Re-running the apply deemed **0** further rows (idempotent).

---

## Repair 2 — Corrupted applicant names (top-5 finding #3)

Names were damaged two ways by the inherited ingest path: **double-encoding
(mojibake)** — UTF-8 bytes stored as if Latin-1 and re-encoded — and
**truncation** at a fixed byte boundary that cut multi-byte Indic characters.

**Principle: never invent a name.** We repair *only* where the transformation
is exactly and verifiably reversible; everything else is flagged for human
re-verification via `name_review = TRUE` + `name_review_reason` (migration
`002_name_review.sql`). No name is ever guessed or completed.

### What the repair does
- **Mojibake** (`name_review_reason = 'mojibake-truncated'`): reverses the
  encoding with `name.encode('latin-1').decode('utf-8')` **only** when that
  round-trips exactly, then flags the row (these rows were also truncated, so
  the decoded name may still be incomplete — fix the encoding, flag the rest).
- **Latin, length 20** (`'latin-truncated-20'`): a tell-tale hard truncation at
  20 characters. **Left unchanged**, flagged for re-verification.
- **Indic, 18–20 bytes** (`'indic-truncated'`): truncated mid-character.
  **Left unchanged**, flagged for re-verification.
- Idempotent: a repaired/flagged row is skipped on re-run.

### Counts (fresh seed)

| Category | Count | Action |
|---|---:|---|
| Mojibake | 60 | encoding repaired (exact) **and** flagged |
| Latin length-20 (truncated) | 195 | flagged, unchanged |
| Indic 18–20 bytes (truncated) | 240 | flagged, unchanged |
| **Total flagged for re-verification** | **495** | — |
| **Names invented / guessed** | **0** | — |

### Before → after samples (mojibake, exact reversal)

| Stored (corrupted) | Repaired |
|---|---|
| `à¦ªà¦¦à§\x8dà¦®à§\x87à¦¶` | `পদ্মেশ` |
| `à¦\x85à¦¨à¦¿à¦®à¦¾ à¦¶` | `অনিমা শ` |
| `à¦\xadà¦¬à§\x87à¦¨ à¦\x95à¦²` | `ভবেন কল` |

Each repaired value re-encodes to exactly the stored bytes, so the reversal is
verifiable. Several remain short because the original was also truncated — hence
they stay flagged for re-verification rather than being treated as complete.

### Flagged-not-changed samples

| Name (unchanged) | Why flagged |
|---|---|
| `Padmeswari Choudhury` (20 chars) | hard truncation at 20 |
| `Phuleswari Choudhury` (20 chars) | hard truncation at 20 |
| `প্ৰণৱ ক` (19 bytes) | Indic truncation mid-name |

### Verification performed
- Dry-run wrote nothing (`name_review` count stayed 0).
- After apply: 60 + 195 + 240 = 495 rows flagged, matching the categories above.
- Re-running the apply repaired/flagged **0** further rows (idempotent).

---

## What was deliberately NOT repaired

- **The 86k historical `02:00 'admin'` approval rows** are reported only (see
  INVESTIGATION.md); they are not rewritten.
- **Truncated names** are never reconstructed — only flagged.
- **Under-60 overdue applications** are never auto-approved — only flagged.

---

## Running on deploy

The repair is idempotent and runs automatically on the VM. The container
entrypoint, after applying migrations:

1. runs the deemed-approval catch-up **with SMS** (`scripts/deemed_approval.py`),
2. then `scripts/repair_data.py --names-only`, which adds the name repairs/flags
   that would otherwise never happen on the VM.

Both are safe to run on every restart — a second run is a no-op (proven by
`tests/test_data_repair.py::test_deploy_repair_is_idempotent_on_rerun`). The
script logs before/after counts, e.g. on first boot against the seed:
`name_review_flagged 0 → 495` (60 mojibake repaired); on the next boot the delta
is zero.
