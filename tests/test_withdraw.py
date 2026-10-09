"""Citizen fix: a safe OTP-verified "correct or withdraw my PENDING application"
flow, audited, only before a decision. Replaces the manual DB deletes the DC
described."""
import pytest

from services import withdraw_application, correct_application, DecisionError
from helpers import insert_application, make_portal_user_legacy, submit_full, row


def _login(client, mobile):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["portal_mobile"] = mobile


def _otp(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT code FROM otps WHERE mobile=%s ORDER BY id DESC LIMIT 1", (mobile,))
        return cur.fetchone()[0]


def test_manage_requires_owner(client, db):
    aid = insert_application(db, mobile="9000000001")
    _login(client, "9999999999")
    assert client.get("/application/%d/manage" % aid).status_code == 403


def test_withdraw_pending_with_otp(client, db):
    aid = insert_application(db, mobile="9000000001", status="PENDING")
    make_portal_user_legacy(db, "9000000001", "01011960")
    _login(client, "9000000001")
    client.get("/application/%d/manage" % aid)          # sends OTP
    code = _otp(db, "9000000001")
    client.post("/application/%d/manage" % aid,
                data={"action": "withdraw", "otp": code}, follow_redirects=True)
    status, _, _, _, _ = row(db, aid)
    assert status == "WITHDRAWN"
    with db.cursor() as cur:
        cur.execute("SELECT action FROM audit_log WHERE application_id=%s", (aid,))
        assert cur.fetchone()[0] == "WITHDRAWN"


def test_withdraw_wrong_otp_keeps_pending(client, db):
    aid = insert_application(db, mobile="9000000001", status="PENDING")
    make_portal_user_legacy(db, "9000000001", "01011960")
    _login(client, "9000000001")
    client.get("/application/%d/manage" % aid)
    client.post("/application/%d/manage" % aid, data={"action": "withdraw", "otp": "000000"})
    assert row(db, aid)[0] == "PENDING"


def test_correct_name_with_otp(client, db):
    aid = insert_application(db, mobile="9000000001", name="Wrong Name", status="PENDING")
    make_portal_user_legacy(db, "9000000001", "01011960")
    _login(client, "9000000001")
    client.get("/application/%d/manage" % aid)
    code = _otp(db, "9000000001")
    client.post("/application/%d/manage" % aid,
                data={"action": "correct", "otp": code, "applicant_name": "Right Name"})
    assert row(db, aid)[3] == "Right Name"


def test_service_cannot_withdraw_decided(db):
    aid = insert_application(db, status="APPROVED", decided_by="admin")
    with pytest.raises(DecisionError):
        withdraw_application(db, aid, "citizen:9000000001")


def test_withdraw_frees_mobile_for_reapply(client, db):
    aid = insert_application(db, mobile="9000000055", status="PENDING")
    make_portal_user_legacy(db, "9000000055", "01011960")
    _login(client, "9000000055")
    client.get("/application/%d/manage" % aid)
    code = _otp(db, "9000000055")
    client.post("/application/%d/manage" % aid, data={"action": "withdraw", "otp": code})
    with client.session_transaction() as s:
        s.clear()
    submit_full(client, db, mobile="9000000055", dob="01/01/1960")
    with db.cursor() as cur:
        cur.execute("SELECT count(*) FROM applications WHERE mobile='9000000055' "
                    "AND status='PENDING'")
        assert cur.fetchone()[0] == 1
