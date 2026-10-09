# Load Test — the month-end spike (finding #4)

The inherited portal opened a **new Postgres connection per request** and held it
through slow work. At month-end, when the whole district checks status and files
before the deadline at once, the database runs out of connections and citizens
get errors — the reported outage.

This test reproduces that surge and measures the fix with real numbers.

## Method

- **Tool:** Locust (`load/locustfile.py`), headless.
- **Scenario:** a tight month-end surge — virtual users hammer the status
  portal (`POST /status`, 5×) and the home page (`GET /`, 1×) with almost no
  think time.
- **Load:** 150 concurrent users, ramped at 75/s, for 30 seconds. Identical for
  both builds.
- **Server:** gunicorn, 2 workers × 80 threads, 30s timeout — identical for both
  builds (so the only variable is the connection handling).
- **Database:** Postgres 15, `max_connections = 100` (the real cap that gets
  exhausted), loaded with the full 100k-row production seed.
- **Connection count:** sampled every 50 ms from `pg_stat_activity`
  (`load/sample_conns.py`); the peak is reported.
- **Builds:**
  - **Before** — the inherited first commit (connection per request).
  - **After** — the current build (bounded pool `DB_POOL_MAX=20` per worker, a
    `get_db` that waits briefly for a free connection instead of erroring, a
    `put_db` that never turns a pool hiccup into a 500, and the acknowledgment
    PDF rendered only after the connection is released).

Reproduce:

```bash
# start each build on its own port, then:
python load/sample_conns.py sewasetu_bench 36 &
locust -f load/locustfile.py --headless -u 150 -r 75 -t 30s \
    --host http://127.0.0.1:<port> --only-summary
```

## Results (real, measured)

| Metric | Before (inherited) | After (fixed) |
|---|---:|---:|
| Total requests (30 s) | 10,809 | 15,238 |
| **Failed requests** | **223 (2.06%)** | **0 (0.00%)** |
| Throughput | 359.6 req/s | 507.1 req/s |
| `POST /status` median | 450 ms | 240 ms |
| `POST /status` p95 | 650 ms | 720 ms |
| `POST /status` p99 | 870 ms | 1,100 ms |
| **Peak DB connections** | **73 → hit the 100 cap** | **41 (bounded)** |
| Failure cause | `FATAL: sorry, too many clients already` (×223) | — none — |

The 223 failures before were **exactly** psycopg2
`OperationalError: FATAL: sorry, too many clients already` — the month-end
outage, reproduced. After the fix there are zero errors: connections are capped
at ~40 (2 workers × a 20-connection pool), so Postgres' 100-connection limit is
never approached.

## Reading the numbers

- **Error rate 2.06% → 0%.** This is the headline: real citizens no longer get
  errors during the surge.
- **Throughput +41%** (360 → 507 req/s). Releasing the connection before slow
  work and reusing pooled connections does more with fewer connections.
- **DB connections bounded** (peak 73/at-cap → 41). The pool is a hard ceiling,
  so one busy service can no longer starve the database.
- **p99 latency rises** (870 ms → 1,100 ms). This is the deliberate trade: when
  the surge exceeds the pool, a request waits a few hundred ms for a free
  connection instead of failing. A slightly slower answer beats an outage.

## Production sizing note

In deployment, size gunicorn's worker/thread concurrency to the pool
(`threads ≈ DB_POOL_MAX`) and the pool to the database's connection budget
(`workers × DB_POOL_MAX < max_connections`), leaving headroom for the scheduler
and admin tools. This test intentionally over-subscribed the pool (80 threads on
20 connections) to prove the fix degrades gracefully even when mis-sized.
