# -*- coding: utf-8 -*-
"""Apply SQL migrations in app/migrations/ in filename order.

Each migration is written to be idempotent (IF NOT EXISTS / ADD COLUMN IF NOT
EXISTS), so this is safe to run on every container start, against a fresh or an
existing production database. It never drops or rewrites data.
"""
import os
import sys
import glob

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import get_conn

MIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "migrations")


def main():
    files = sorted(glob.glob(os.path.join(MIG_DIR, "*.sql")))
    conn = get_conn()
    conn.autocommit = True
    try:
        cur = conn.cursor()
        for path in files:
            with open(path) as fh:
                cur.execute(fh.read())
            print("applied %s" % os.path.basename(path))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
