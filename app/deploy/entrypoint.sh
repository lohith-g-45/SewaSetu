#!/bin/sh
# Container entrypoint for the web app.
# 1) wait for Postgres, 2) apply idempotent migrations, 3) run the RTPS
# deemed-approval catch-up (safe/idempotent after any downtime), 4) serve.
set -e

echo "[entrypoint] waiting for database..."
python - <<'PY'
import time, sys
sys.path.insert(0, "/app")
import services
for i in range(60):
    try:
        c = services.get_conn(); c.close()
        print("[entrypoint] database is up"); break
    except Exception as e:
        if i == 59:
            print("[entrypoint] database not reachable:", e); raise
        time.sleep(2)
PY

echo "[entrypoint] applying migrations..."
python /app/scripts/migrate.py

echo "[entrypoint] running deemed-approval catch-up (with SMS)..."
python /app/scripts/deemed_approval.py || echo "[entrypoint] catch-up failed (non-fatal); cron will retry"

echo "[entrypoint] repairing corrupted names (idempotent; backlog handled above)..."
python /app/scripts/repair_data.py --names-only || echo "[entrypoint] name repair failed (non-fatal)"

echo "[entrypoint] starting server: $*"
exec "$@"
