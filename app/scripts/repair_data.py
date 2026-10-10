# -*- coding: utf-8 -*-
"""Idempotent, audited data-repair migration.

Repairs the production data damaged by the inherited bugs, with before/after
counts, and is safe to run on every deploy/startup (a second run is a no-op).

  python app/scripts/repair_data.py --dry-run       # preview, write nothing
  python app/scripts/repair_data.py                 # names + backlog
  python app/scripts/repair_data.py --names-only     # only the name repair/flag
  python app/scripts/repair_data.py --backlog-only   # only the deemed-approval backlog

Never wipes or re-seeds. Deemed-approval backlog is back-dated to SLA expiry and
skips ineligible (<60) rows; truncated names are flagged (never invented) and
mojibake is repaired only where the reverse decoding is exact.

On deploy the entrypoint runs the SMS-sending deemed-approval job separately, so
startup uses --names-only to add the name repairs/flags that would otherwise
never happen on the VM.
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import get_conn, repair_names, run_deemed_approval


def _counts(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM applications WHERE status='DEEMED_APPROVED'")
        deemed = cur.fetchone()[0]
        try:
            cur.execute("SELECT count(*) FROM applications WHERE name_review=TRUE")
            flagged = cur.fetchone()[0]
        except Exception:  # noqa: BLE001  (column may not exist pre-migration)
            conn.rollback()
            flagged = None
    return {"deemed_approved": deemed, "name_review_flagged": flagged}


def main():
    dry = "--dry-run" in sys.argv
    names_only = "--names-only" in sys.argv
    backlog_only = "--backlog-only" in sys.argv
    do_names = not backlog_only
    do_backlog = not names_only

    conn = get_conn()
    try:
        before = _counts(conn)
        names = repair_names(conn, dry_run=dry) if do_names else None
        backlog = run_deemed_approval(conn, dry_run=dry) if do_backlog else None
        after = _counts(conn)
    finally:
        conn.close()

    summary = {
        "mode": "dry-run" if dry else "applied",
        "scope": "names-only" if names_only else ("backlog-only" if backlog_only else "all"),
        "before": before,
        "after": after,
        "names": None if names is None else {
            k: names[k] for k in
            ("mojibake_repaired", "flagged_latin", "flagged_indic", "flagged_total")},
        "backlog": None if backlog is None else {
            "deemed_approved": backlog["count"],
            "flagged_ineligible": len(backlog["flagged_ineligible"])},
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
