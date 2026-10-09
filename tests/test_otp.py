"""Security fix: captcha never checked; OTP abuse.

The captcha was generated but never verified; OTPs had no single-use, no verify
attempt limit, and no send rate limit (6-digit brute force). These pin the
hardened behaviour. OTP times are IST wall-clock.
"""
from datetime import timedelta

import services
from helpers import insert_otp, count_otps


def _captcha(client, answer):
    with client.session_transaction() as s:
        s["captcha_answer"] = answer


def _applying(client, mobile):
    with client.session_transaction() as s:
        s["apply_mobile"] = mobile


def test_wrong_captcha_blocks_otp(client, db):
    _captcha(client, 7)
    r = client.post("/apply", data={"mobile": "9000000001", "captcha": "8"})
    assert count_otps(db, "9000000001") == 0
    assert b"security" in r.data.lower()


def test_correct_captcha_sends_otp(client, db):
    _captcha(client, 7)
    client.post("/apply", data={"mobile": "9000000001", "captcha": "7"})
    assert count_otps(db, "9000000001") == 1


def test_otp_is_single_use(client, db):
    _applying(client, "9000000001")
    insert_otp(db, "9000000001", "123456")
    r1 = client.post("/verify", data={"otp": "123456"}, follow_redirects=False)
    assert r1.status_code == 302 and "/form/1" in r1.headers["Location"]
    r2 = client.post("/verify", data={"otp": "123456"}, follow_redirects=True)
    assert b"Invalid" in r2.data or b"new OTP" in r2.data


def test_otp_verify_attempt_limit(client, db):
    _applying(client, "9000000001")
    insert_otp(db, "9000000001", "123456")
    for _ in range(5):
        client.post("/verify", data={"otp": "000000"})
    # After the limit the correct code no longer works until a new OTP is sent.
    r = client.post("/verify", data={"otp": "123456"}, follow_redirects=True)
    assert b"too many" in r.data.lower() or b"new otp" in r.data.lower()


def test_otp_send_rate_limited_per_mobile(client, db):
    _captcha(client, 7)
    for _ in range(10):
        with client.session_transaction() as s:
            s["captcha_answer"] = 7
        client.post("/apply", data={"mobile": "9000000001", "captcha": "7"})
    # Capped well below 10 sends/hour for one mobile.
    assert count_otps(db, "9000000001") <= 5


def test_expired_otp_rejected(client, db):
    _applying(client, "9000000001")
    insert_otp(db, "9000000001", "123456",
               created_at=services.now_ist_naive() - timedelta(minutes=10))
    r = client.post("/verify", data={"otp": "123456"}, follow_redirects=True)
    assert b"expired" in r.data.lower()
