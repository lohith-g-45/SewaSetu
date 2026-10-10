# -*- coding: utf-8 -*-
"""Business logic + authorization for the Citizen and Admin MCP servers.

These functions take the raw HTTP ``Authorization`` header and enforce identity
themselves, so they can be unit-tested without a live MCP transport. The thin
MCP tool wrappers in ``mcp_server`` only extract the header from the request
context and delegate here. Every function calls the same ``services`` layer the
web routes use, so the MCP surface can never diverge from the portal.
"""
import os

import services
from services import AuthError

ADMIN_ACTOR = "admin-mcp"


def _default_sms(mobile, text):
    """Send an SMS via the configured gateway (best-effort; errors are ignored)."""
    try:
        import requests
        url = services.cfg("app", "sms_gateway_url", "SMS_GATEWAY_URL",
                           "http://smsgw:8025")
        requests.post(url + "/api/send", json={"to": mobile, "text": text}, timeout=5)
    except Exception:  # noqa: BLE001
        pass


# ---- identity -------------------------------------------------------------

def _bearer(authorization):
    if not authorization:
        raise AuthError("missing Authorization header")
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise AuthError("expected 'Authorization: Bearer <token>'")
    return parts[1].strip()


def citizen_mobile(authorization):
    """The mobile a citizen token authenticates, or AuthError."""
    return services.verify_citizen_token(_bearer(authorization))


def require_admin(authorization):
    """Raise AuthError unless the caller presents the admin MCP token."""
    if not services.admin_mcp_token_valid(_bearer(authorization)):
        raise AuthError("admin privileges required")
    return True


def _app_public(row):
    # row: application_no, applicant_name, mobile, status, submitted_at, decided_at
    return {
        "application_no": row[0],
        "applicant_name": row[1],
        "status": row[3],
        "status_label": services.status_label(row[3]),
        "submitted_at": row[4].isoformat() if row[4] else None,
        "decided_at": row[5].isoformat() if row[5] else None,
    }


_APP_COLS = ("application_no, applicant_name, mobile, status, "
             "submitted_at, decided_at")


# ---- citizen tools --------------------------------------------------------

def citizen_list_my_applications(authorization):
    """Every application belonging to the authenticated citizen's mobile."""
    mobile = citizen_mobile(authorization)
    conn = services.get_conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT " + _APP_COLS + " FROM applications "
                    "WHERE mobile = %s ORDER BY submitted_at DESC", (mobile,))
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()
    return [_app_public(r) for r in rows]


def citizen_get_application_status(authorization, application_no):
    """Status of ONE application, only if it belongs to the caller.

    A citizen may never read another citizen's application: a mismatch raises
    the same error as a missing row, so existence is not leaked (no IDOR).
    """
    mobile = citizen_mobile(authorization)
    conn = services.get_conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT " + _APP_COLS + " FROM applications "
                    "WHERE application_no = %s", (application_no,))
        row = cur.fetchone()
        cur.close()
    finally:
        conn.close()
    if not row or row[2] != mobile:
        raise AuthError("application not found or not yours")
    return _app_public(row)


# ---- admin tools ----------------------------------------------------------

def admin_list_pending(authorization, limit=50):
    require_admin(authorization)
    limit = max(1, min(int(limit), 500))
    conn = services.get_conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT " + _APP_COLS + " FROM applications "
                    "WHERE status = 'PENDING' ORDER BY submitted_at ASC "
                    "LIMIT %s", (limit,))
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()
    return [_app_public(r) for r in rows]


def admin_approve(authorization, application_id, reason=None):
    require_admin(authorization)
    conn = services.get_conn()
    try:
        services.approve_application(conn, int(application_id), ADMIN_ACTOR, reason)
    finally:
        conn.close()
    return {"application_id": int(application_id), "status": "APPROVED"}


def admin_reject(authorization, application_id, reason=None):
    require_admin(authorization)
    conn = services.get_conn()
    try:
        services.reject_application(conn, int(application_id), ADMIN_ACTOR, reason)
    finally:
        conn.close()
    return {"application_id": int(application_id), "status": "REJECTED"}


def admin_run_deemed_approval(authorization, dry_run=True):
    require_admin(authorization)
    conn = services.get_conn()
    try:
        res = services.run_deemed_approval(conn, dry_run=bool(dry_run))
    finally:
        conn.close()
    return {
        "dry_run": bool(dry_run),
        "deemed_approved": res["count"],
        "flagged_ineligible": len(res.get("flagged_ineligible", [])),
    }


# ---- citizen application tools (pre-auth: a new applicant has no token yet) --

def citizen_request_otp(mobile, send=None):
    """Send a login/apply OTP to a mobile (per-mobile hourly rate limit). The
    code is delivered by SMS, not returned."""
    conn = services.get_conn()
    try:
        services.request_otp(conn, mobile, send=send or _default_sms)
    finally:
        conn.close()
    return {"sent": True, "mobile": mobile}


def citizen_submit_application(mobile, otp, applicant_name, dob, village, block,
                               bank_account, ifsc="", marital_status="",
                               gender="", husband_name="", husband_employer=""):
    """Verify the OTP and submit a pension application. Raises OtpError or
    SubmissionError (surfaced as an MCP tool error) on any rejection."""
    conn = services.get_conn()
    try:
        services.verify_otp(conn, mobile, otp)
        res = services.submit_application(
            conn, mobile=mobile, applicant_name=applicant_name, dob=dob,
            village=village, block=block, bank_account=bank_account, ifsc=ifsc,
            marital_status=marital_status, gender=gender,
            husband_name=husband_name, husband_employer=husband_employer)
    finally:
        conn.close()
    return {"application_no": res["application_no"], "status": "PENDING"}
