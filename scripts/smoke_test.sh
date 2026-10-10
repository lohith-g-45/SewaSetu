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

# Real MCP check over the wire with curl only (no host Python needed). The
# servers run stateless with JSON responses, so an initialize and an
# unauthenticated tool call are plain HTTP POSTs. A 421 "Invalid Host" or a 404
# is a FAIL, and an unauthenticated tool call must come back as an auth error.
MCP_ACCEPT="application/json, text/event-stream"

mcp_initialize() {  # label  url
  local label="$1" url="$2" code
  code=$(curl -sS -m 20 -o /tmp/mcp.body -w "%{http_code}" -X POST "$url" \
    -H "Content-Type: application/json" -H "Accept: $MCP_ACCEPT" \
    -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"smoke","version":"1"}}}' \
    2>/dev/null || echo 000)
  if [ "$code" = "200" ] && grep -q '"serverInfo"' /tmp/mcp.body; then
    echo "  ok   $label initialize ($url)"
  else
    local hint=""
    [ "$code" = "421" ] && hint=" (Invalid Host — SITE_ADDRESS/allowed_hosts)"
    [ "$code" = "404" ] && hint=" (routing/path)"
    echo "  FAIL $label initialize: HTTP $code$hint  ($url)"; fail=1
  fi
}

mcp_unauth_refused() {  # label  url  tool
  curl -sS -m 20 -o /tmp/mcp.body -X POST "$2" \
    -H "Content-Type: application/json" -H "Accept: $MCP_ACCEPT" \
    -d "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/call\",\"params\":{\"name\":\"$3\",\"arguments\":{}}}" \
    2>/dev/null || true
  if grep -qiE '"isError":[[:space:]]*true' /tmp/mcp.body \
     && grep -qiE 'authorization|auth|token' /tmp/mcp.body; then
    echo "  ok   $1 $3 refused without credentials"
  else
    echo "  FAIL $1 $3 not properly refused: $(head -c 120 /tmp/mcp.body)"; fail=1
  fi
}

echo "  -- MCP protocol check (initialize + authz, curl only) --"
mcp_initialize "citizen" "$BASE/mcp/citizen/"
mcp_initialize "citizen (no slash)" "$BASE/mcp/citizen"
mcp_initialize "admin" "$BASE/mcp/admin/"
mcp_initialize "admin (no slash)" "$BASE/mcp/admin"
mcp_unauth_refused "citizen" "$BASE/mcp/citizen/" "list_my_applications"
mcp_unauth_refused "admin" "$BASE/mcp/admin/" "list_pending"

echo
if [ "$fail" = "0" ]; then echo "SMOKE TEST PASSED"; else echo "SMOKE TEST FAILED"; fi
exit $fail
