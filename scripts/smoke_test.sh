#!/usr/bin/env bash
# Public smoke test for a deployed Sewa Setu. Hits the real endpoints over the
# network and fails loudly if anything is wrong. Safe to run against production.
#
#   ./scripts/smoke_test.sh https://<ip>.sslip.io
#
# Checks: /healthz (200 + git SHA), home page, the public /evals dashboard, and
# that the citizen MCP endpoint rejects an unauthenticated call.
set -u

BASE="${1:-http://127.0.0.1:8000}"
BASE="${BASE%/}"
fail=0

check() {  # name  expected_code  url  [extra curl args...]
  local name="$1" expect="$2" url="$3"; shift 3
  local code
  code=$(curl -sS -o /tmp/smoke.body -w "%{http_code}" "$url" "$@" 2>/dev/null || echo 000)
  if [ "$code" = "$expect" ]; then
    echo "  ok   $name ($code)"
  else
    echo "  FAIL $name: expected $expect, got $code  ($url)"
    fail=1
  fi
}

echo "Smoke test against $BASE"
check "healthz"        200 "$BASE/healthz"
if grep -q '"git_sha"' /tmp/smoke.body 2>/dev/null; then
  echo "       git_sha: $(sed 's/.*"git_sha": *"\([^"]*\)".*/\1/' /tmp/smoke.body)"
else
  echo "  FAIL healthz body has no git_sha"; fail=1
fi
check "home page"      200 "$BASE/"
check "status login"   200 "$BASE/status"
check "evals dashboard" 200 "$BASE/evals"

# Real MCP check: both endpoints must complete an initialize over this URL
# (a 421 "Invalid Host header" is a FAIL, not a pass), and unauthenticated
# citizen/admin tool calls must be rejected with a clear auth error.
echo "  -- MCP protocol check (initialize + authz) --"
if command -v python3 >/dev/null 2>&1; then
  if python3 "$(dirname "$0")/mcp_smoke.py" "$BASE"; then
    echo "  ok   MCP endpoints reachable and authz-enforced"
  else
    echo "  FAIL MCP protocol check (see above)"; fail=1
  fi
else
  echo "  FAIL python3 not available to run the MCP protocol check"; fail=1
fi

echo
if [ "$fail" = "0" ]; then echo "SMOKE TEST PASSED"; else echo "SMOKE TEST FAILED"; fi
exit $fail
