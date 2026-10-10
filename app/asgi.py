# -*- coding: utf-8 -*-
"""Single ASGI entrypoint: the Flask portal plus both MCP servers.

Routes:
  /mcp/citizen   -> Citizen MCP (streamable HTTP)
  /mcp/admin     -> Admin MCP (streamable HTTP)
  /*             -> the existing Flask application (served as WSGI)

Run with:
  uvicorn asgi:application --host 0.0.0.0 --port 8000
or under gunicorn with uvicorn workers:
  gunicorn asgi:application -k uvicorn.workers.UvicornWorker
"""
import contextlib

from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.middleware import Middleware
from a2wsgi import WSGIMiddleware


class NormalizeMcpPath:
    """Make the MCP endpoints reachable without the trailing slash.

    The MCP apps are mounted at ``/mcp/citizen`` and ``/mcp/admin`` with their
    route at ``/``, so only the slashed paths match and the bare paths 404. We
    rewrite the bare path to the slashed one in-process (no redirect), so a POST
    keeps its method and body — safe for MCP clients that don't follow redirects.
    """

    _BARE = {"/mcp/citizen", "/mcp/admin"}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") in self._BARE:
            scope = dict(scope)
            scope["path"] = scope["path"] + "/"
            raw = scope.get("raw_path")
            if raw:
                scope["raw_path"] = raw + b"/"
        await self.app(scope, receive, send)

from mcp_server import citizen_mcp, admin_mcp, build_transport_security
import app as flask_module

# DNS-rebinding protection stays ON, but with the deployment's own host added
# (from SITE_ADDRESS) so external agents aren't 421'd. Without this the SDK
# defaults to localhost-only and every request from a real domain fails.
_transport_security = build_transport_security()

# stateless_http=True: no per-session server state, so requests are independent
# and work across multiple gunicorn workers. With stateful sessions, a session
# created on one worker is unknown to the next (the deployment runs >1 worker),
# which 404'd follow-up/termination requests and crashed clients mid-session.
# json_response=True returns plain JSON rather than an SSE stream, which suits
# these request/response tools and makes the endpoints curl-testable.
# streamable_http_path="/" so the endpoint is exactly the mount path
# (/mcp/citizen), not /mcp/citizen/mcp.
citizen_app = citizen_mcp.streamable_http_app(
    streamable_http_path="/", transport_security=_transport_security,
    stateless_http=True, json_response=True)
admin_app = admin_mcp.streamable_http_app(
    streamable_http_path="/", transport_security=_transport_security,
    stateless_http=True, json_response=True)


@contextlib.asynccontextmanager
async def lifespan(_app):
    # Both MCP session managers need their lifespans running.
    async with contextlib.AsyncExitStack() as stack:
        await stack.enter_async_context(
            citizen_app.router.lifespan_context(citizen_app))
        await stack.enter_async_context(
            admin_app.router.lifespan_context(admin_app))
        yield


application = Starlette(
    lifespan=lifespan,
    middleware=[Middleware(NormalizeMcpPath)],
    routes=[
        Mount("/mcp/citizen", app=citizen_app),
        Mount("/mcp/admin", app=admin_app),
        Mount("/", app=WSGIMiddleware(flask_module.app)),
    ],
)
