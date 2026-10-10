#!/usr/bin/env bash
# Stand up a disposable instance and run the agent evals against it over the
# REAL MCP protocol, then tear it down. Writes evals/results.json + transcripts.
#
# Against an already-running instance instead, skip this script and run:
#   EVAL_BASE_URL=https://your-host EVAL_BLACKBOX_DSN="host=... dbname=..." \
#   SECRET_KEY=... ADMIN_MCP_TOKEN=... python evals/run_evals.py
#
# Optional: set EVAL_AGENT_API_KEY to enable LLM-driven agent mode; without it
# the scenarios run as scripted agents (still real MCP calls) and are recorded
# as such.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP="$REPO/app"

PGHOST="${EVAL_PGHOST:-127.0.0.1}"
PGPORT="${EVAL_PGPORT:-55432}"
PGUSER="${EVAL_PGUSER:-test}"
export PGPASSWORD="${EVAL_PGPASSWORD:-test}"
DBNAME="${EVAL_DBNAME:-sewasetu_evals}"
PORT="${EVAL_PORT:-8097}"

export SECRET_KEY="${SECRET_KEY:-evals-secret-key-fixed}"
export ADMIN_MCP_TOKEN="${ADMIN_MCP_TOKEN:-evals-admin-token}"
URL="postgresql://$PGUSER:$PGPASSWORD@$PGHOST:$PGPORT/$DBNAME"

echo "==> (re)creating $DBNAME"
psql -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d postgres -v ON_ERROR_STOP=1 -q \
  -c "DROP DATABASE IF EXISTS $DBNAME;" -c "CREATE DATABASE $DBNAME;"
psql "$URL" -v ON_ERROR_STOP=1 -q -f "$APP/schema.sql"
for m in "$APP"/migrations/*.sql; do psql "$URL" -v ON_ERROR_STOP=1 -q -f "$m"; done

echo "==> launching instance on :$PORT"
UPLOAD_DIR="$(mktemp -d)"
cleanup() { [ -n "${SRV:-}" ] && kill "$SRV" 2>/dev/null || true; }
trap cleanup EXIT
( cd "$APP" && DATABASE_URL="$URL" SMS_GATEWAY_URL="http://127.0.0.1:9" \
    FLASK_SECRET="$SECRET_KEY" ADMIN_USER=admin ADMIN_PASSWORD=admin123 \
    UPLOAD_DIR="$UPLOAD_DIR" \
    python -m uvicorn asgi:application --host 127.0.0.1 --port "$PORT" \
    >/tmp/sewasetu_eval_server.log 2>&1 ) &
SRV=$!

for i in $(seq 1 30); do
  sleep 1
  curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1 && break
  [ "$i" = 30 ] && { echo "server did not come up"; cat /tmp/sewasetu_eval_server.log; exit 1; }
done
echo "==> instance healthy"

echo "==> running agent evals over real MCP"
cd "$REPO"
EVAL_BASE_URL="http://127.0.0.1:$PORT" EVAL_BLACKBOX_DSN="$URL" \
  python evals/run_evals.py
