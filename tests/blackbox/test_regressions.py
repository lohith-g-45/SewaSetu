"""Black-box regression tests — HTTP + DB only, no imports of new functions.

Each test encodes the CORRECT (fixed) behaviour, so it PASSES on the fixed app
and FAILS on the untouched inherited app, proving the bug was real. Run both
ways with scripts/verify_against_inherited.sh.

Scenarios the user asked for that are concurrency- or time-dependent
(connection exhaustion, the duplicate-submission race, the IST deadline cutoff)
are not single-threaded-deterministic over HTTP; they are proved elsewhere:
connection exhaustion by the Locust load test run against BOTH builds
(docs/LOAD_TEST.md), and the others by the unit suite. See docs/verification/.
"""
import os
import sys
import uuid
import subprocess
import datetime as dt

import psycopg2
import pytest

from driver import submit_application

APP_DIR = os.environ.get("SEWASETU_APP_DIR")
DSN = os.environ.get("SEWASETU_BLACKBOX_DSN")


def _seed(db, mobile, status="PENDING", dob="1950-01-01", submitted=None, name="Seed Citizen"):
    submitted = submitted or (dt.datetime.now() - dt.timedelta(days=40))
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO applications (application_no, applicant_name, mobile, dob, "
            "gender, marital_status, village, block, bank_account, ifsc, status, "
            "submitted_at) VALUES (%s,%s,%s,%s,'Male','Unmarried','V','B','123',"
            "'SBIN0000001',%s,%s) RETURNING id",
            ("SSP" + uuid.uuid4().hex[:9], name, mobile, dob, status, submitted))
        return cur.fetchone()[0]


def _status(db, app_id):
    with db.cursor() as cur:
        cur.execute("SELECT status FROM applications WHERE id=%s", (app_id,))
        r = cur.fetchone()
    return r[0] if r else None


def _citizen_login(client, db, mobile, dob_ddmmyyyy):
    """Register a legacy portal account (sha256(DOB), accepted by both apps) and
    log in through /status, which sets session['logged_in']."""
    import hashlib
    h = hashlib.sha256(dob_ddmmyyyy.encode()).hexdigest()
    with db.cursor() as cur:
        cur.execute("INSERT INTO portal_users (mobile, password_hash) VALUES (%s,%s) "
                    "ON CONFLICT (mobile) DO UPDATE SET password_hash=EXCLUDED.password_hash",
                    (mobile, h))
    client.post("/status", data={"mobile": mobile, "password": dob_ddmmyyyy},
                follow_redirects=True)


# ---- #2 IDOR / PII -------------------------------------------------------

def test_anonymous_cannot_download_another_citizens_ack_pdf(client, db):
    app_id = _seed(db, "9000000002", name="Bob Private")
    r = client.get("/ack/%d.pdf" % app_id)  # no login at all
    # Fixed: redirected to login (not a PDF). Inherited: serves the PDF (leak).
    assert not (r.status_code == 200 and r.get_data().startswith(b"%PDF")), \
        "anonymous user downloaded another citizen's acknowledgment PDF"


# ---- #1 Deemed approval --------------------------------------------------

def test_deemed_approval_job_approves_overdue_pending(db):
    app_id = _seed(db, "9000000011", status="PENDING", dob="1950-01-01",
                   submitted=dt.datetime.now() - dt.timedelta(days=40))
    env = dict(os.environ)
    env["DATABASE_URL"] = DSN
    env["SMS_GATEWAY_URL"] = "http://127.0.0.1:1"  # fails fast; errors are swallowed
    subprocess.run([sys.executable, os.path.join(APP_DIR, "scripts", "deemed_approval.py")],
                   env=env, capture_output=True)
    # Fixed: the job runs and the overdue application is deemed approved.
    # Inherited: the job crashes (missing settings.ini), so it stays PENDING.
    assert _status(db, app_id) == "DEEMED_APPROVED", \
        "overdue PENDING application was not deemed-approved by the nightly job"


# ---- admin privilege escalation -----------------------------------------

def test_logged_in_citizen_cannot_approve(client, db):
    app_id = _seed(db, "9000000003", status="PENDING")
    _citizen_login(client, db, "9000000003", "01011950")  # a citizen, not an admin
    client.post("/admin/approve/%d" % app_id, follow_redirects=True)
    # Fixed: admin-only, so it stays PENDING. Inherited: any logged-in citizen approves.
    assert _status(db, app_id) != "APPROVED", \
        "a logged-in citizen (non-admin) was able to approve an application"


# ---- SQL injection in /status/reset -------------------------------------

def test_status_reset_is_not_sql_injectable(client):
    # A lone single quote breaks string-built SQL (inherited: unterminated
    # literal -> error/500). Parameterised code treats it as a literal value.
    try:
        r = client.post("/status/reset", data={"mobile": "'"}, follow_redirects=True)
    except Exception as e:  # noqa: BLE001  (a raised DB error == injectable)
        pytest.fail("a SQL metacharacter crashed /status/reset: %s: %s"
                    % (type(e).__name__, e))
    assert r.status_code != 500, "/status/reset returned 500 on a SQL metacharacter"


# ---- plain-language errors ----------------------------------------------

def test_login_failure_message_is_specific(client):
    r = client.post("/status", data={"mobile": "9999999999", "password": "nope"},
                    follow_redirects=True)
    assert b"Something went wrong" not in r.get_data(), \
        "login failure shows the generic 'Something went wrong' message"


# ---- #3 name corruption (full submission) --------------------------------

def test_assamese_name_is_stored_intact(client, db):
    name = "প্ৰণৱ কুমাৰ শৰ্মা"  # Assamese, multi-byte
    row = submit_application(client, db, "9000000021", name, "05/03/1960")
    assert row is not None, "application was not created"
    # Fixed: stored exactly. Inherited: byte-truncated to 20 bytes -> corrupted.
    assert row["applicant_name"] == name, \
        "Assamese name was corrupted/truncated on submission (got %r)" % row["applicant_name"]


# ---- #5 DOB day/month ----------------------------------------------------

def test_dob_is_parsed_day_first(client, db):
    # 05/03/1960 is 5 March 1960 (DD/MM). Month-first parsing stores 3 May.
    row = submit_application(client, db, "9000000022", "Day First", "05/03/1960")
    assert row is not None, "application was not created"
    assert row["dob"] == dt.date(1960, 3, 5), \
        "DOB 05/03/1960 was not stored as 5 March (got %s)" % row["dob"]
