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
from a2wsgi import WSGIMiddleware

from mcp_server import citizen_mcp, admin_mcp
import app as flask_module

# streamable_http_path="/" so the endpoint is exactly the mount path
# (/mcp/citizen), not /mcp/citizen/mcp.
citizen_app = citizen_mcp.streamable_http_app(streamable_http_path="/")
admin_app = admin_mcp.streamable_http_app(streamable_http_path="/")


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
    routes=[
        Mount("/mcp/citizen", app=citizen_app),
        Mount("/mcp/admin", app=admin_app),
        Mount("/", app=WSGIMiddleware(flask_module.app)),
    ],
)
