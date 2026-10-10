#!/usr/bin/env python3
"""Real MCP smoke check over the public URL.

Unlike a curl status check, this speaks the actual MCP protocol:

  1. initialize() on /mcp/citizen/ and /mcp/admin/ — must SUCCEED. A 421
     "Invalid Host header" (DNS-rebinding protection misconfigured) is a hard
     FAIL here, not a pass.
  2. an unauthenticated citizen PII tool call must be rejected with a clear
     auth error (not served, not a generic crash).
  3. an admin tool call with no admin token must be rejected the same way.

Usage:  python scripts/mcp_smoke.py https://<host>
Exit code 0 = all good, 1 = something wrong.
"""
import sys
import asyncio

import httpx2
from mcp.client.streamable_http import streamable_http_client
from mcp import ClientSession

INIT_OK = "initialize"


def _err_text(res):
    return res.content[0].text if res.content else ""


async def _one(base, label, endpoint, tool, args):
    """Return list of (ok, message) checks for one endpoint."""
    url = base + endpoint
    out = []
    try:
        async with httpx2.AsyncClient() as hc:  # deliberately NO Authorization
            async with streamable_http_client(url, http_client=hc,
                                              terminate_on_close=False) as (r, w, *_):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    out.append((True, "%s MCP initialize succeeded (%s)" % (label, url)))
                    res = await s.call_tool(tool, args)
                    txt = _err_text(res)
                    looks_auth = any(k in txt.lower()
                                     for k in ("authorization", "token", "auth", "unauthor"))
                    if res.is_error and looks_auth:
                        out.append((True, "%s %s without credentials rejected: %r"
                                    % (label, tool, txt[:80])))
                    elif res.is_error:
                        out.append((False, "%s %s rejected but with an unclear error: %r"
                                    % (label, tool, txt[:120])))
                    else:
                        out.append((False, "%s %s was SERVED without credentials (leak!)"
                                    % (label, tool)))
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "421" in msg or "Invalid Host" in msg:
            out.append((False, "%s MCP returned 421 Invalid Host — allowed_hosts "
                        "misconfigured for this URL (%s)" % (label, url)))
        else:
            out.append((False, "%s MCP transport error at %s: %s: %s"
                        % (label, url, type(e).__name__, msg[:120])))
    return out


async def main(base):
    base = base.rstrip("/")
    checks = []
    checks += await _one(base, "citizen", "/mcp/citizen/", "list_my_applications", {})
    checks += await _one(base, "admin", "/mcp/admin/", "list_pending", {"limit": 1})
    ok_all = True
    for ok, msg in checks:
        print("  %s %s" % ("ok  " if ok else "FAIL", msg))
        ok_all = ok_all and ok
    return 0 if ok_all else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python scripts/mcp_smoke.py https://<host>", file=sys.stderr)
        sys.exit(2)
    sys.exit(asyncio.run(main(sys.argv[1])))
