# -*- coding: utf-8 -*-
"""Idempotent, audited data-repair migration.

Repairs the production data damaged by the inherited bugs, with before/after
counts. Run with --dry-run first to preview.

  python app/scripts/repair_data.py --dry-run
  python app/scripts/repair_data.py           # apply

Never wipes or re-seeds. Deemed-approval backlog is back-dated to SLA expiry and
skips ineligible (<60) rows; truncated names are flagged (never invented) and
mojibake is repaired only where the reverse decoding is exact.
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import get_conn, repair_names, run_deemed_approval


def main():
    dry = "--dry-run" in sys.argv
    conn = get_conn()
    try:
        names = repair_names(conn, dry_run=dry)
        backlog = run_deemed_approval(conn, dry_run=dry)
    finally:
        conn.close()
    summary = {
        "mode": "dry-run" if dry else "applied",
        "names": {k: names[k] for k in
                  ("mojibake_repaired", "flagged_latin", "flagged_indic", "flagged_total")},
        "backlog": {"deemed_approved": backlog["count"],
                    "flagged_ineligible": len(backlog["flagged_ineligible"])},
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
