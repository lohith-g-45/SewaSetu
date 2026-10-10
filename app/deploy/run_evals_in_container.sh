#!/bin/bash
# Runs inside a one-off container of the deployed image (see
# scripts/run_live_evals.sh). It:
#   1. creates an ISOLATED eval database on the db service (production DB is
#      never touched — the agent scenarios seed/truncate, so they must not run
#      against production);
#   2. starts a throwaway app instance of this same image bound to that eval DB;
#   3. runs the agent scenarios + unit checks against that instance, AND a
#      non-destructive live probe against the real public URL ($SITE_URL);
#   4. writes results to $EVAL_RESULTS_OUT (a shared volume the live /evals
#      dashboard serves), so the dashboard updates with no rebuild and no push.
set -euo pipefail

: "${DB_HOST:?}"; : "${DB_USER:?}"; : "${DB_PASSWORD:?}"; : "${SITE_URL:?}"
DB_PORT="${DB_PORT:-5432}"
EVAL_DB="${EVAL_DB_NAME:-sewasetu_evals}"
EVAL_RESULTS_OUT="${EVAL_RESULTS_OUT:-/var/sewasetu/evals/results.json}"
ADMIN_DSN="host=$DB_HOST port=$DB_PORT dbname=postgres user=$DB_USER password=$DB_PASSWORD"
EVAL_DSN="host=$DB_HOST port=$DB_PORT dbname=$EVAL_DB user=$DB_USER password=$DB_PASSWORD"
export PYTHONPATH=/app

echo "==> (re)creating isolated eval DB '$EVAL_DB' (production DB untouched)"
python - "$ADMIN_DSN" "$EVAL_DSN" "$EVAL_DB" <<'PY'
import sys, glob, psycopg2
admin_dsn, eval_dsn, name = sys.argv[1], sys.argv[2], sys.argv[3]
c = psycopg2.connect(admin_dsn); c.autocommit = True; cur = c.cursor()
cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname=%s AND pid<>pg_backend_pid()", (name,))
cur.execute("DROP DATABASE IF EXISTS " + name)
cur.execute("CREATE DATABASE " + name)
c.close()
c = psycopg2.connect(eval_dsn); c.autocommit = True; cur = c.cursor()
cur.execute(open("/app/schema.sql").read())
for f in sorted(glob.glob("/app/migrations/*.sql")):
    cur.execute(open(f).read())
c.close()
print("    eval DB ready")
PY

echo "==> starting throwaway app instance on 127.0.0.1:8000 (bound to eval DB)"
DATABASE_URL="postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:$DB_PORT/$EVAL_DB" \
  python -m uvicorn asgi:application --host 127.0.0.1 --port 8000 \
  >/tmp/evalapp.log 2>&1 &
APP_PID=$!
trap 'kill "$APP_PID" 2>/dev/null || true' EXIT

for i in $(seq 1 30); do
  sleep 1
  if python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" 2>/dev/null; then
    break
  fi
  [ "$i" = 30 ] && { echo "throwaway app did not start"; cat /tmp/evalapp.log; exit 1; }
done
echo "    instance healthy"

echo "==> running evals (agent scenarios vs eval instance; live probe vs $SITE_URL)"
mkdir -p "$(dirname "$EVAL_RESULTS_OUT")"
EVAL_BASE_URL="http://127.0.0.1:8000" \
EVAL_BLACKBOX_DSN="$EVAL_DSN" \
EVAL_LIVE_PROBE_URL="$SITE_URL" \
EVAL_RESULTS_OUT="$EVAL_RESULTS_OUT" \
  python /app/evals/run_evals.py
