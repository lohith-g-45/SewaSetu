"""Security fix: SQL injection in /status/reset.

The reset endpoint built SQL with string formatting
(`... WHERE mobile = '%s' % mobile`). These assert that injection payloads
neither error (500) nor affect other accounts after parameterisation.
"""
from helpers import make_portal_user_legacy


def _hashes(db):
    with db.cursor() as cur:
        cur.execute("SELECT mobile, password_hash FROM portal_users ORDER BY mobile")
        return dict(cur.fetchall())


def test_quote_payload_does_not_500(client, db):
    make_portal_user_legacy(db, "9000000001", "01011960")
    r = client.post("/status/reset", data={"mobile": "9')--"})
    assert r.status_code != 500  # redirects to the OTP step; never a SQL error


def test_boolean_injection_does_not_touch_other_accounts(client, db):
    make_portal_user_legacy(db, "9000000001", "01011960")
    make_portal_user_legacy(db, "9000000002", "02021961")
    before = _hashes(db)
    client.post("/status/reset", data={"mobile": "' OR '1'='1"})
    assert _hashes(db) == before  # no account's password changed
