"""Regression for the production-only MCP failure: both MCP endpoints returned
HTTP 421 "Invalid Host header" for every external request.

Root cause: ``MCPServer.streamable_http_app`` defaults ``host="127.0.0.1"``,
which auto-enables DNS-rebinding protection with ``allowed_hosts`` = localhost
only. Behind Caddy the browser/agent sends ``Host: <SITE_ADDRESS>``, which is not
localhost, so the transport middleware rejects it with 421 before auth is ever
reached. Evals/smoke passed only because they ran on localhost.

These tests drive the real ASGI app over a Host header equal to SITE_ADDRESS and
assert the request is NOT 421 and an MCP ``initialize`` succeeds, while a bogus
host is still rejected (DNS-rebinding protection stays ON).
"""
import os
import asyncio
import importlib

import httpx2

INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "pytest", "version": "1"}}}
HEADERS = {"Accept": "application/json, text/event-stream",
           "Content-Type": "application/json"}


def _post_initialize(site_address, host, endpoint):
    """Build the app with SITE_ADDRESS set, run its lifespan, and POST an MCP
    initialize with the given Host header. Returns (status_code, body_text)."""
    os.environ["SITE_ADDRESS"] = site_address
    os.environ.setdefault("ADMIN_MCP_TOKEN", "test-admin-token")
    import asgi
    importlib.reload(asgi)  # re-read SITE_ADDRESS into the transport settings

    async def run():
        app = asgi.application
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            async with httpx2.AsyncClient(transport=transport) as c:
                r = await c.post("http://internal" + endpoint, json=INIT,
                                 headers={**HEADERS, "Host": host})
                return r.status_code, r.text

    return asyncio.run(run())


def test_production_host_not_rejected_citizen():
    site = "34.100.253.46.sslip.io"
    code, body = _post_initialize(site, site, "/mcp/citizen/")
    assert code != 421, "citizen MCP rejected the deployment's own Host with 421"
    assert code == 200 and '"result"' in body, "MCP initialize did not succeed"


def test_production_host_not_rejected_admin():
    site = "34.100.253.46.sslip.io"
    code, body = _post_initialize(site, site, "/mcp/admin/")
    assert code != 421, "admin MCP rejected the deployment's own Host with 421"
    assert code == 200 and '"result"' in body, "MCP initialize did not succeed"


def test_site_host_with_explicit_port_accepted():
    # Caddy may forward Host with the :443 suffix; it must still be allowed.
    site = "34.100.253.46.sslip.io"
    code, _ = _post_initialize(site, site + ":443", "/mcp/citizen/")
    assert code != 421


def test_bogus_host_still_rejected():
    # DNS-rebinding protection must stay ON: an unknown Host is still 421.
    code, _ = _post_initialize("34.100.253.46.sslip.io",
                               "evil.attacker.example", "/mcp/citizen/")
    assert code == 421


def test_localhost_still_allowed_for_internal_healthchecks():
    code, body = _post_initialize("34.100.253.46.sslip.io",
                                  "127.0.0.1:8000", "/mcp/citizen/")
    assert code == 200 and '"result"' in body


# The trailing slash is a trap: an assessor typing /mcp/citizen (no slash) must
# still reach the server, not get a 404. We route the bare path to the same MCP
# app in-process (no redirect), so a POST with its body still works.
def test_citizen_without_trailing_slash_works():
    site = "34.100.253.46.sslip.io"
    code, body = _post_initialize(site, site, "/mcp/citizen")
    assert code == 200 and '"result"' in body, "bare /mcp/citizen did not reach the MCP app"


def test_admin_without_trailing_slash_works():
    site = "34.100.253.46.sslip.io"
    code, body = _post_initialize(site, site, "/mcp/admin")
    assert code == 200 and '"result"' in body, "bare /mcp/admin did not reach the MCP app"
