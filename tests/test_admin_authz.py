"""Security fix: admin privilege escalation.

/admin/approve and /admin/reject checked `logged_in`, not `admin`, so any
logged-in citizen could approve/reject, and decided_by was never set. Now only
admins may decide, decided_by is recorded, and every decision is audited.
"""
import pytest
from services import approve_application, reject_application, DecisionError
from helpers import insert_application, row


def _citizen(client):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["portal_mobile"] = "9000000001"


def _admin(client):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["admin"] = True


def test_citizen_cannot_approve(client, db):
    aid = insert_application(db)
    _citizen(client)
    r = client.post("/admin/approve/%d" % aid)
    assert r.status_code == 403
    assert row(db, aid)[0] == "PENDING"


def test_citizen_cannot_reject(client, db):
    aid = insert_application(db)
    _citizen(client)
    r = client.post("/admin/reject/%d" % aid)
    assert r.status_code == 403
    assert row(db, aid)[0] == "PENDING"


def test_anonymous_cannot_approve(client, db):
    aid = insert_application(db)
    r = client.post("/admin/approve/%d" % aid)
    assert r.status_code == 403
    assert row(db, aid)[0] == "PENDING"


def test_admin_approve_records_decider(client, appmod, db):
    aid = insert_application(db)
    _admin(client)
    client.post("/admin/approve/%d" % aid, data={"reason": "verified age proof"})
    status, _, decided_by, _, _ = row(db, aid)
    assert status == "APPROVED"
    assert decided_by == appmod.ADMIN_USERNAME
    with db.cursor() as cur:
        cur.execute("SELECT action, actor FROM audit_log WHERE application_id=%s", (aid,))
        assert cur.fetchone() == ("APPROVED", appmod.ADMIN_USERNAME)


def test_service_decide_requires_pending(db):
    aid = insert_application(db, status="APPROVED", decided_by="admin")
    with pytest.raises(DecisionError):
        approve_application(db, aid, "admin", "x")
