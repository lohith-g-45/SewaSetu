#!/usr/bin/env bash
# Prove the regression tests are real: run tests/blackbox against the UNTOUCHED
# inherited app (git worktree at the first commit) — they must FAIL — and against
# the current fixed app — they must PASS. Saves both outputs to docs/verification/.
#
# Requires a disposable Postgres at 127.0.0.1:55432 (user/pass=test/test), the
# same one the unit tests use.
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
INHERITED_COMMIT="de92004460b400012e8a4ebab0c316581a54f075"
WORKTREE="/tmp/claude-0/inherited"
DSN="host=127.0.0.1 port=55432 user=test password=test dbname=sewasetu_bb"
OUTDIR="$REPO/docs/verification"
mkdir -p "$OUTDIR"
export PGPASSWORD=test

echo "== preparing disposable DB sewasetu_bb =="
psql -h 127.0.0.1 -p 55432 -U test -d postgres -c "DROP DATABASE IF EXISTS sewasetu_bb;" \
  -c "CREATE DATABASE sewasetu_bb;" >/dev/null

echo "== preparing inherited worktree @ ${INHERITED_COMMIT:0:7} =="
if [ ! -d "$WORKTREE" ]; then
  git -C "$REPO" worktree add -q --detach "$WORKTREE" "$INHERITED_COMMIT"
fi
# Point the inherited app's config at the disposable DB and a temp upload dir.
INH_UPLOADS="$(mktemp -d)"
python3 - "$WORKTREE/app/config/app.ini" "$INH_UPLOADS" <<'PY'
import sys, configparser
p, uploads = sys.argv[1], sys.argv[2]
c = configparser.ConfigParser(); c.read(p)
c.set("database", "host", "127.0.0.1"); c.set("database", "port", "55432")
c.set("database", "name", "sewasetu_bb")
c.set("database", "user", "test"); c.set("database", "password", "test")
c.set("app", "upload_dir", uploads)
with open(p, "w") as f: c.write(f)
print("patched", p)
PY

run_suite() {  # label  app_dir  extra_env...
  local label="$1" app_dir="$2"; shift 2
  echo
  echo "================ $label ================"
  env "$@" \
      SEWASETU_APP_DIR="$app_dir" \
      SEWASETU_BLACKBOX_DSN="$DSN" \
      UPLOAD_DIR="$(mktemp -d)" \
      python3 -m pytest "$REPO/tests/blackbox" \
        --confcutdir="$REPO/tests/blackbox" -p no:cacheprovider -v
}

# --- inherited: expect FAILURES ---
run_suite "INHERITED (expect FAIL)" "$WORKTREE/app" \
  > "$OUTDIR/inherited.txt" 2>&1
INH_RC=$?
sed -n '1,200p' "$OUTDIR/inherited.txt" | tail -40

# --- fixed: expect PASS ---
run_suite "FIXED / main (expect PASS)" "$REPO/app" \
  DATABASE_URL="$DSN" SECRET_KEY="verify-secret" ADMIN_PASSWORD="verify-admin" \
  ADMIN_MCP_TOKEN="verify-token" SMS_GATEWAY_URL="http://127.0.0.1:1" \
  > "$OUTDIR/fixed.txt" 2>&1
FIX_RC=$?
sed -n '1,200p' "$OUTDIR/fixed.txt" | tail -40

echo
echo "================ RESULT ================"
INH_FAILS=$(grep -cE "FAILED" "$OUTDIR/inherited.txt" || true)
FIX_PASS=$(grep -E "passed" "$OUTDIR/fixed.txt" | tail -1)
echo "Inherited: rc=$INH_RC, $INH_FAILS test(s) FAILED (bugs reproduced)"
echo "Fixed:     rc=$FIX_RC, $FIX_PASS"

if [ "$INH_RC" -ne 0 ] && [ "$FIX_RC" -eq 0 ]; then
  echo "VERIFICATION PASSED: bugs fail on inherited, fixed on main."
  exit 0
else
  echo "VERIFICATION INCONCLUSIVE: expected inherited to fail and fixed to pass."
  exit 1
fi
