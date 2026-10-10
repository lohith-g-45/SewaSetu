# -*- coding: utf-8 -*-
"""Citizen and Admin MCP servers (official MCP Python SDK, streamable HTTP).

Two separate servers so the citizen surface can never reach an admin tool:
  - Citizen MCP  -> mounted at /mcp/citizen
  - Admin   MCP  -> mounted at /mcp/admin

Every tool reads the request's ``Authorization: Bearer <token>`` header and
delegates to ``mcp_tools``, which enforces identity and calls the shared
``services`` layer (the same code the web portal uses). Tools never trust a
header as an identity assertion beyond what the signed/shared token proves.
"""
from mcp.server.mcpserver import MCPServer, Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

import mcp_tools
import services
from services import AuthError, OtpError, SubmissionError


def build_transport_security():
    """TransportSecuritySettings for the streamable-HTTP apps.

    Keeps DNS-rebinding protection ON (do NOT disable it) but allows the
    deployment's own host from the environment, so external agents can connect
    while a forged Host is still rejected with 421. See services.mcp_allowed_hosts.
    """
    hosts, origins = services.mcp_allowed_hosts()
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


def _auth(ctx):
    headers = ctx.headers or {}
    # Starlette Headers are case-insensitive; fall back for plain dicts.
    return headers.get("authorization") or headers.get("Authorization")


def _guard(fn, *args, **kwargs):
    """Run a tool and surface known domain errors to the caller verbatim.

    The SDK only forwards a ``ToolError`` message to the client; any other
    exception reaches the model as a generic "Error executing tool" string.
    An agent (or a citizen applying through one) needs the actual reason —
    "that OTP has expired", "applicant must be at least 60" — so we translate
    our deliberate, user-facing exceptions into ``ToolError``. Unexpected bugs
    are left to the SDK's generic masking on purpose.
    """
    try:
        return fn(*args, **kwargs)
    except (OtpError, SubmissionError) as exc:
        raise ToolError(exc.user_message) from exc
    except AuthError as exc:
        raise ToolError(str(exc)) from exc


citizen_mcp = MCPServer(
    name="SewaSetu Citizen",
    instructions="Look up the status of pension applications you own. "
                 "Authenticate with a citizen bearer token issued after OTP login.",
)

admin_mcp = MCPServer(
    name="SewaSetu Admin",
    instructions="Review pending pension applications and record decisions. "
                 "Requires the admin bearer token.",
)


# ---- citizen tools --------------------------------------------------------

@citizen_mcp.tool()
def list_my_applications(ctx: Context) -> list:
    """List all pension applications belonging to the authenticated citizen."""
    return _guard(mcp_tools.citizen_list_my_applications, _auth(ctx))


@citizen_mcp.tool()
def get_application_status(application_no: str, ctx: Context) -> dict:
    """Get the status of one of YOUR applications by its application number.

    Returns an error if the application does not exist or is not yours.
    """
    return _guard(mcp_tools.citizen_get_application_status, _auth(ctx), application_no)


@citizen_mcp.tool()
def request_otp(mobile: str) -> dict:
    """Send a one-time password by SMS to start a pension application for this
    mobile number. The code is delivered by SMS (not returned here)."""
    return _guard(mcp_tools.citizen_request_otp, mobile)


@citizen_mcp.tool()
def submit_application(mobile: str, otp: str, applicant_name: str, dob: str,
                       village: str, block: str, bank_account: str,
                       ifsc: str = "", marital_status: str = "",
                       gender: str = "", husband_name: str = "",
                       husband_employer: str = "") -> dict:
    """Submit a pension application after verifying the OTP sent to this mobile.

    dob must be DD/MM/YYYY (day first). Returns the application number, or an
    error explaining what to fix (wrong/expired OTP, under-age, duplicate, etc.).
    """
    return _guard(
        mcp_tools.citizen_submit_application,
        mobile, otp, applicant_name, dob, village, block, bank_account,
        ifsc=ifsc, marital_status=marital_status, gender=gender,
        husband_name=husband_name, husband_employer=husband_employer)


# ---- admin tools ----------------------------------------------------------

@admin_mcp.tool()
def list_pending(ctx: Context, limit: int = 50) -> list:
    """List the oldest PENDING applications awaiting a decision."""
    return _guard(mcp_tools.admin_list_pending, _auth(ctx), limit=limit)


@admin_mcp.tool()
def approve_application(application_id: int, ctx: Context, reason: str = "") -> dict:
    """Approve a PENDING application (audited)."""
    return _guard(mcp_tools.admin_approve, _auth(ctx), application_id, reason or None)


@admin_mcp.tool()
def reject_application(application_id: int, ctx: Context, reason: str = "") -> dict:
    """Reject a PENDING application (audited)."""
    return _guard(mcp_tools.admin_reject, _auth(ctx), application_id, reason or None)


@admin_mcp.tool()
def run_deemed_approval(ctx: Context, dry_run: bool = True) -> dict:
    """Run the RTPS deemed-approval sweep. Use dry_run=True to preview counts."""
    return _guard(mcp_tools.admin_run_deemed_approval, _auth(ctx), dry_run=dry_run)
