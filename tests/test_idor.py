"""Finding 2 (top-5 #2): PII exposure / IDOR.

`/ack/<id>.pdf` had no auth at all and `/application/<id>` only checked "logged
in", so anyone could read ~100k citizens' bank details. Access must require
ownership (the logged-in citizen's mobile matches the application), with admins
allowed and the just-submitted applicant allowed to fetch their own receipt.
"""
from helpers import insert_application


def _owner(client, mobile):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["portal_mobile"] = mobile


def _admin(client):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["admin"] = True


def test_ack_pdf_anonymous_denied(client, db):
    aid = insert_application(db, mobile="9000000001")
    r = client.get("/ack/%d.pdf" % aid)
    assert r.status_code != 200
    assert "application/pdf" not in r.headers.get("Content-Type", "")


def test_ack_pdf_owner_allowed(client, db):
    aid = insert_application(db, mobile="9000000001")
    _owner(client, "9000000001")
    r = client.get("/ack/%d.pdf" % aid)
    assert r.status_code == 200
    assert r.data[:4] == b"%PDF"


def test_ack_pdf_other_citizen_forbidden(client, db):
    aid = insert_application(db, mobile="9000000001")
    _owner(client, "9999999999")
    r = client.get("/ack/%d.pdf" % aid)
    assert r.status_code == 403


def test_application_view_other_citizen_forbidden(client, db):
    aid = insert_application(db, mobile="9000000001", bank_account="SECRET123456")
    _owner(client, "9999999999")
    r = client.get("/application/%d" % aid)
    assert r.status_code == 403
    assert b"SECRET123456" not in r.data


def test_application_view_owner_allowed(client, db):
    aid = insert_application(db, mobile="9000000001", bank_account="SECRET123456")
    _owner(client, "9000000001")
    r = client.get("/application/%d" % aid)
    assert r.status_code == 200
    assert b"SECRET123456" in r.data


def test_admin_can_view_any_application(client, db):
    aid = insert_application(db, mobile="9000000001")
    _admin(client)
    r = client.get("/application/%d" % aid)
    assert r.status_code == 200


def test_ack_allowed_right_after_submission(client, db):
    # The confirmation page lets a just-submitted applicant download their
    # receipt before they have logged in; a per-session owned-id grant covers it.
    aid = insert_application(db, mobile="9000000001")
    with client.session_transaction() as s:
        s["owned_app_ids"] = [aid]
    r = client.get("/ack/%d.pdf" % aid)
    assert r.status_code == 200
    assert r.data[:4] == b"%PDF"
