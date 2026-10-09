"""Authorization for the Citizen and Admin MCP servers.

Pins the two properties that matter: a citizen can only ever see their own
applications (no IDOR across citizens), and a citizen can never invoke an admin
tool. Exercised through the real auth + service code the MCP wrappers call.
"""
import pytest

import services
from services import AuthError
import mcp_tools
from helpers import insert_application


ADMIN_TOKEN = "admin-mcp-secret-for-tests"


@pytest.fixture(autouse=True)
def _admin_token(monkeypatch):
    monkeypatch.setenv("ADMIN_MCP_TOKEN", ADMIN_TOKEN)


def _app_no(db, app_id):
    with db.cursor() as cur:
        cur.execute("SELECT application_no FROM applications WHERE id=%s", (app_id,))
        return cur.fetchone()[0]


def _cit(mobile):
    return "Bearer " + services.issue_citizen_token(mobile)


def test_citizen_lists_only_own_applications(db):
    insert_application(db, mobile="9000000001", name="Alice")
    insert_application(db, mobile="9000000002", name="Bob")
    out = mcp_tools.citizen_list_my_applications(_cit("9000000001"))
    assert len(out) == 1
    assert out[0]["applicant_name"] == "Alice"


def test_citizen_cannot_read_another_citizens_application(db):
    insert_application(db, mobile="9000000001", name="Alice")
    bob_id = insert_application(db, mobile="9000000002", name="Bob")
    bob_no = _app_no(db, bob_id)
    # Alice asks for Bob's application number -> denied, existence not leaked.
    with pytest.raises(AuthError):
        mcp_tools.citizen_get_application_status(_cit("9000000001"), bob_no)


def test_citizen_reads_own_application(db):
    aid = insert_application(db, mobile="9000000001", status="DEEMED_APPROVED")
    res = mcp_tools.citizen_get_application_status(_cit("9000000001"), _app_no(db, aid))
    assert res["status"] == "DEEMED_APPROVED"
    assert res["status_label"] == "Approved (deemed under RTPS Act)"


def test_citizen_cannot_use_admin_tools(db):
    aid = insert_application(db, mobile="9000000001")
    cit = _cit("9000000001")
    with pytest.raises(AuthError):
        mcp_tools.admin_approve(cit, aid)
    with pytest.raises(AuthError):
        mcp_tools.admin_list_pending(cit)
    with pytest.raises(AuthError):
        mcp_tools.admin_run_deemed_approval(cit, dry_run=True)


def test_missing_or_bad_token_is_rejected(db):
    with pytest.raises(AuthError):
        mcp_tools.citizen_list_my_applications(None)
    with pytest.raises(AuthError):
        mcp_tools.citizen_list_my_applications("Bearer not-a-real-token")
    with pytest.raises(AuthError):
        mcp_tools.admin_list_pending("Bearer wrong-admin-token")


def test_admin_token_can_approve_and_is_audited(db):
    aid = insert_application(db, mobile="9000000009")
    res = mcp_tools.admin_approve("Bearer " + ADMIN_TOKEN, aid, reason="verified")
    assert res["status"] == "APPROVED"
    with db.cursor() as cur:
        cur.execute("SELECT status FROM applications WHERE id=%s", (aid,))
        assert cur.fetchone()[0] == "APPROVED"
        cur.execute("SELECT count(*) FROM audit_log WHERE application_id=%s "
                    "AND action='APPROVED'", (aid,))
        assert cur.fetchone()[0] == 1


def test_logged_in_citizen_gets_working_mcp_token(client):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["portal_mobile"] = "9000000001"
    r = client.get("/account/mcp-token")
    assert r.status_code == 200
    tok = r.get_json()["token"]
    assert services.verify_citizen_token(tok) == "9000000001"


def test_anonymous_cannot_get_mcp_token(client):
    r = client.get("/account/mcp-token")
    assert r.status_code != 200  # must be redirected to login, never a token
