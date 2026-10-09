"""Shared helpers for the test suite."""
import hashlib
import uuid
from datetime import datetime, timedelta

import services  # app dir is on sys.path via conftest

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def insert_application(db, mobile="9000000001", name="Test Citizen",
                       dob="1960-01-01", status="PENDING", submitted_at=None,
                       block="Sonari", village="Kakotibari",
                       bank_account="1234567890123", ifsc="SBIN0000001",
                       gender="Male", marital_status="Married",
                       decided_at=None, decided_by=None):
    if submitted_at is None:
        submitted_at = datetime(2026, 1, 1, 10, 0, 0)
    with db.cursor() as cur:
        cur.execute(
            """INSERT INTO applications
               (application_no, applicant_name, mobile, dob, gender, marital_status,
                village, block, bank_account, ifsc, status, submitted_at,
                decided_at, decided_by)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            ("SSP" + uuid.uuid4().hex[:9], name, mobile, dob, gender, marital_status,
             village, block, bank_account, ifsc, status, submitted_at,
             decided_at, decided_by))
        return cur.fetchone()[0]


def make_portal_user_legacy(db, mobile, dob_ddmmyyyy):
    """Create a portal account the OLD way (unsalted SHA-256 of DOB)."""
    h = hashlib.sha256(dob_ddmmyyyy.encode()).hexdigest()
    with db.cursor() as cur:
        cur.execute("INSERT INTO portal_users (mobile, password_hash) VALUES (%s,%s) "
                    "ON CONFLICT (mobile) DO UPDATE SET password_hash = EXCLUDED.password_hash",
                    (mobile, h))


def insert_otp(db, mobile, code, created_at=None, used=False, attempts=0):
    if created_at is None:
        created_at = services.now_ist_naive()
    with db.cursor() as cur:
        cur.execute("INSERT INTO otps (mobile, code, created_at, used, attempts) "
                    "VALUES (%s,%s,%s,%s,%s) RETURNING id",
                    (mobile, code, created_at, used, attempts))
        return cur.fetchone()[0]


def count_otps(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT count(*) FROM otps WHERE mobile=%s", (mobile,))
        return cur.fetchone()[0]


def latest_otp(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT code FROM otps WHERE mobile=%s ORDER BY id DESC LIMIT 1", (mobile,))
        row = cur.fetchone()
        return row[0] if row else None


def submit_full(client, db, mobile="9000000001", name="Test Citizen",
                dob="01/01/1960", gender="Male", marital_status="Married",
                village="Kakotibari", block="Sonari",
                bank_account="1234567890123", ifsc="SBIN0000001",
                captcha="anything", husband_name="", husband_employer="",
                document=("proof.pdf", MINIMAL_PDF)):
    """Drive the whole citizen journey with the Flask test client and return the
    final response. OTP is read from the DB (SMS is captured, not delivered)."""
    import io
    client.get("/apply")
    # Satisfy the captcha: set a known answer and submit it.
    with client.session_transaction() as s:
        s["captcha_answer"] = 42
    client.post("/apply", data={"mobile": mobile, "captcha": "42"})
    code = latest_otp(db, mobile)
    client.post("/verify", data={"otp": code})
    client.post("/form/1", data={"applicant_name": name, "dob": dob, "gender": gender,
                                 "marital_status": marital_status,
                                 "husband_name": husband_name,
                                 "husband_employer": husband_employer})
    client.post("/form/2", data={"village": village, "block": block})
    client.post("/form/3", data={"bank_account": bank_account, "ifsc": ifsc})
    fname, content = document
    client.post("/upload", data={"document": (io.BytesIO(content), fname)},
                content_type="multipart/form-data")
    return client.post("/declaration", data={"agree": "1"}, follow_redirects=True)


def find_by_mobile(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT id, applicant_name, dob, status FROM applications "
                    "WHERE mobile=%s ORDER BY id DESC LIMIT 1", (mobile,))
        return cur.fetchone()


def row(db, app_id):
    with db.cursor() as cur:
        cur.execute("SELECT status, decided_at, decided_by, applicant_name, dob "
                    "FROM applications WHERE id=%s", (app_id,))
        return cur.fetchone()
