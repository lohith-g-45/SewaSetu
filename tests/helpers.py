"""Shared helpers for the test suite."""
import hashlib
from datetime import datetime, timedelta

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
            ("SSP" + mobile[-6:], name, mobile, dob, gender, marital_status,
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


def latest_otp(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT code FROM otps WHERE mobile=%s ORDER BY id DESC LIMIT 1", (mobile,))
        row = cur.fetchone()
        return row[0] if row else None


def row(db, app_id):
    with db.cursor() as cur:
        cur.execute("SELECT status, decided_at, decided_by, applicant_name, dob "
                    "FROM applications WHERE id=%s", (app_id,))
        return cur.fetchone()
