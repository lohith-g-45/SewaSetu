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

# Citizen MCP must refuse an unauthenticated initialize (not 200 OK).
code=$(curl -sS -o /dev/null -w "%{http_code}" -X POST "$BASE/mcp/citizen/" \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' 2>/dev/null || echo 000)
if [ "$code" = "200" ]; then
  echo "  FAIL citizen MCP answered an unauthenticated tools/list with 200"; fail=1
else
  echo "  ok   citizen MCP rejects unauthenticated call ($code)"
fi

echo
if [ "$fail" = "0" ]; then echo "SMOKE TEST PASSED"; else echo "SMOKE TEST FAILED"; fi
exit $fail
