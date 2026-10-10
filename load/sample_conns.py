# -*- coding: utf-8 -*-
"""Sample the live Postgres connection count for a database while a load test
runs, and report the peak. Real numbers for the docs/LOAD_TEST.md before/after table.

    python load/sample_conns.py <dbname> <seconds>
"""
import os
import sys
import time

import psycopg2

DSN = os.environ.get("BENCH_ADMIN_DSN",
                     "host=127.0.0.1 port=55432 user=test password=test dbname=postgres")


def main():
    dbname = sys.argv[1] if len(sys.argv) > 1 else "sewasetu_bench"
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
    conn = psycopg2.connect(DSN)
    conn.autocommit = True
    peak = 0
    samples = 0
    end = time.time() + seconds
    while time.time() < end:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM pg_stat_activity WHERE datname=%s",
                        (dbname,))
            n = cur.fetchone()[0]
        peak = max(peak, n)
        samples += 1
        time.sleep(0.05)
    conn.close()
    print("peak_connections=%d samples=%d db=%s" % (peak, samples, dbname))


if __name__ == "__main__":
    main()
