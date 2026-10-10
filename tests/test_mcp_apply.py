"""Citizen MCP application tools (request_otp + submit_application) over the
shared service layer. Exercises the agent-facing apply path used by the evals."""
import pytest

import services
import mcp_tools
from helpers import insert_application


def _otp_code(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT code FROM otps WHERE mobile=%s ORDER BY id DESC LIMIT 1",
                    (mobile,))
        return cur.fetchone()[0]


def test_request_otp_then_submit_creates_application(db):
    mcp_tools.citizen_request_otp("9000000201", send=lambda m, t: None)
    otp = _otp_code(db, "9000000201")
    res = mcp_tools.citizen_submit_application(
        "9000000201", otp, "Ratna Das", "05/03/1960", "Kakotibari", "Sonari",
        "1234567890123", ifsc="SBIN0000001", marital_status="Unmarried")
    assert res["application_no"].startswith("SSP")
    with db.cursor() as cur:
        cur.execute("SELECT dob, status FROM applications WHERE mobile=%s", ("9000000201",))
        dob, status = cur.fetchone()
    assert str(dob) == "1960-03-05" and status == "PENDING"  # day-first


def test_submit_with_wrong_otp_is_rejected(db):
    mcp_tools.citizen_request_otp("9000000202", send=lambda m, t: None)
    with pytest.raises(services.OtpError):
        mcp_tools.citizen_submit_application(
            "9000000202", "000000", "X", "05/03/1960", "V", "B", "123")


def test_submit_under_60_is_rejected(db):
    mcp_tools.citizen_request_otp("9000000203", send=lambda m, t: None)
    otp = _otp_code(db, "9000000203")
    with pytest.raises(services.SubmissionError) as ei:
        mcp_tools.citizen_submit_application(
            "9000000203", otp, "Young Person", "05/03/1990", "V", "B", "123")
    assert ei.value.code == "ineligible"


def test_submit_duplicate_is_rejected(db):
    insert_application(db, mobile="9000000204")  # already has an application
    mcp_tools.citizen_request_otp("9000000204", send=lambda m, t: None)
    otp = _otp_code(db, "9000000204")
    with pytest.raises(services.SubmissionError) as ei:
        mcp_tools.citizen_submit_application(
            "9000000204", otp, "Dup Person", "05/03/1960", "V", "B", "123")
    assert ei.value.code == "duplicate"
