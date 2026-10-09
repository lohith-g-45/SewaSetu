"""Security fix: weak citizen auth.

Passwords were unsalted SHA-256 of the DOB; reset put it back to DOB; no
lockout. Now: legacy logins keep working but are transparently rehashed to
bcrypt, repeated failures lock the account, and reset is OTP-verified. Existing
citizens must NEVER lose access.
"""
from datetime import timedelta

import services
from helpers import make_portal_user_legacy, insert_otp


def _hash(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT password_hash FROM portal_users WHERE mobile=%s", (mobile,))
        return cur.fetchone()[0]


def test_legacy_dob_login_still_works(client, db):
    make_portal_user_legacy(db, "9000000001", "01011960")
    r = client.post("/status", data={"mobile": "9000000001", "password": "01011960"},
                    follow_redirects=True)
    assert b"No application found" in r.data or b"Application Status" in r.data


def test_legacy_login_rehashes_to_bcrypt(client, db):
    make_portal_user_legacy(db, "9000000001", "01011960")
    assert not _hash(db, "9000000001").startswith("$2")
    client.post("/status", data={"mobile": "9000000001", "password": "01011960"})
    assert _hash(db, "9000000001").startswith("$2")
    # and the same password still works after the upgrade
    with client.session_transaction() as s:
        s.clear()
    r = client.post("/status", data={"mobile": "9000000001", "password": "01011960"},
                    follow_redirects=True)
    assert b"Incorrect" not in r.data


def test_account_locks_after_repeated_failures(client, db):
    make_portal_user_legacy(db, "9000000001", "01011960")
    for _ in range(5):
        client.post("/status", data={"mobile": "9000000001", "password": "wrong"})
    # Even the correct password is refused while locked.
    r = client.post("/status", data={"mobile": "9000000001", "password": "01011960"})
    assert b"locked" in r.data.lower()


def test_reset_is_otp_verified(client, db):
    make_portal_user_legacy(db, "9000000001", "01011960")
    old = _hash(db, "9000000001")
    # Step 1 sends an OTP but does NOT change the password.
    client.post("/status/reset", data={"mobile": "9000000001"})
    assert _hash(db, "9000000001") == old
    code = None
    with db.cursor() as cur:
        cur.execute("SELECT code FROM otps WHERE mobile='9000000001' ORDER BY id DESC LIMIT 1")
        code = cur.fetchone()[0]
    # Step 2: OTP + new password.
    client.post("/status/reset/verify", data={"otp": code, "new_password": "newpass123"})
    assert _hash(db, "9000000001").startswith("$2")
    # Old DOB password no longer works; new one does.
    r_old = client.post("/status", data={"mobile": "9000000001", "password": "01011960"})
    assert b"Incorrect" in r_old.data
    r_new = client.post("/status", data={"mobile": "9000000001", "password": "newpass123"},
                        follow_redirects=True)
    assert b"Incorrect" not in r_new.data


def test_reset_unknown_mobile_no_enumeration(client, db):
    r = client.post("/status/reset", data={"mobile": "9999999999"}, follow_redirects=True)
    assert b"if that mobile number has an account" in r.data.lower()
