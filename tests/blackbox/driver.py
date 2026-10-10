"""Black-box submission driver: drives the real multi-step application flow over
HTTP (the Flask test client), the same way a citizen would, against either the
inherited or the fixed app. Uses only HTTP routes + the OTP row in the DB."""
import re
import io

MIN_PDF = b"%PDF-1.4\n1 0 obj<< >>\nendobj\ntrailer<< >>\n%%EOF\n"


def _captcha_answer(html):
    m = re.search(r"(\d+)\s*\+\s*(\d+)", html)
    return str(int(m.group(1)) + int(m.group(2))) if m else "0"


def _latest_otp(db, mobile):
    with db.cursor() as cur:
        cur.execute("SELECT code FROM otps WHERE mobile=%s ORDER BY id DESC LIMIT 1",
                    (mobile,))
        row = cur.fetchone()
    return row[0] if row else None


def submit_application(client, db, mobile, name, dob, marital="Unmarried",
                       village="Kakotibari", block="Sonari",
                       bank_account="1234567890123", ifsc="SBIN0000001",
                       gender="Male"):
    """Run apply -> OTP -> 3 form steps -> upload -> declaration. Returns the
    applications row (or None if no row was created)."""
    # 1. apply (answer the captcha the page shows; inherited ignores it, fixed checks it)
    page = client.get("/apply")
    captcha = _captcha_answer(page.get_data(as_text=True))
    client.post("/apply", data={"mobile": mobile, "captcha": captcha},
                follow_redirects=True)
    # 2. OTP from the DB, then verify
    otp = _latest_otp(db, mobile)
    client.post("/verify", data={"otp": otp}, follow_redirects=True)
    # 3. form steps (all fields go in step 1; steps 2 and 3 just advance)
    client.post("/form/1", data={
        "applicant_name": name, "dob": dob, "gender": gender,
        "marital_status": marital, "village": village, "block": block,
        "bank_account": bank_account, "ifsc": ifsc,
    }, follow_redirects=True)
    client.post("/form/2", data={}, follow_redirects=True)
    client.post("/form/3", data={}, follow_redirects=True)
    # 4. upload a valid PDF
    client.post("/upload", data={"document": (io.BytesIO(MIN_PDF), "doc.pdf")},
                content_type="multipart/form-data", follow_redirects=True)
    # 5. declaration -> submission
    client.post("/declaration", data={"agree": "1"}, follow_redirects=True)

    with db.cursor() as cur:
        cur.execute("SELECT id, applicant_name, dob, status FROM applications "
                    "WHERE mobile=%s ORDER BY id DESC LIMIT 1", (mobile,))
        row = cur.fetchone()
    if not row:
        return None
    return {"id": row[0], "applicant_name": row[1], "dob": row[2], "status": row[3]}
