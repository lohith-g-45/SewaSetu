# -*- coding: utf-8 -*-
"""
Sewa Setu - Old Age Pension Portal
Government of Purvanchal, Department of Social Welfare

Developed by: Netlink Infosolutions Pvt Ltd (2023)
Maintenance contract ended 31/01/2026.
"""

import os
import io
import csv
import json
import hmac
import uuid
import random
import hashlib
import configparser
from datetime import datetime, date, timedelta

import requests
import psycopg2
from flask import (Flask, request, session, redirect, url_for, render_template,
                   flash, send_file, abort, jsonify)
from fpdf import FPDF

import services
from services import sanitize_name

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(BASE_DIR, "fonts")


def pdf_font_for(text):
    """Pick an embedded Unicode font that can render this text.

    Helvetica (the old choice) can't draw Indic script and printed "?". Noto
    Sans Bengali covers Assamese/Bengali and basic Latin; Devanagari falls back
    to its own font."""
    for ch in text or "":
        o = ord(ch)
        if 0x0980 <= o <= 0x09FF:
            return "NotoBengali"
        if 0x0900 <= o <= 0x097F:
            return "NotoDeva"
    return "Helvetica"  # Latin-only values: Helvetica (Noto Bengali lacks Latin)

config = configparser.ConfigParser()
config.read(os.path.join(BASE_DIR, "config", "app.ini"))

app = Flask(__name__)
# Secrets come from the environment; the committed ini holds none. In dev with
# no SECRET_KEY set, fall back to a random key (sessions won't survive restart).
app.secret_key = services.cfg("app", "secret_key", "SECRET_KEY") or os.urandom(32).hex()
app.config["PERMANENT_SESSION_LIFETIME"] = services.session_lifetime()

ADMIN_USERNAME = services.cfg("app", "admin_username", "ADMIN_USERNAME", "admin")
# No default: if ADMIN_PASSWORD is unset, admin login is disabled (no backdoor).
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

SMS_GATEWAY_URL = services.cfg("app", "sms_gateway_url", "SMS_GATEWAY_URL", "http://smsgw:8025")
OTP_VALIDITY_SECONDS = int(services.cfg("app", "otp_validity_seconds", "OTP_VALIDITY_SECONDS", "300"))
UPLOAD_DIR = services.cfg("app", "upload_dir", "UPLOAD_DIR", "/var/sewasetu/uploads")
SCHEME_DEADLINE = services.scheme_deadline()
MIN_AGE = int(services.cfg("pension", "min_age", "MIN_AGE", "60"))
SLA_DAYS = services.sla_days()

# OTP abuse controls (per mobile, never global — a month-end spike of distinct
# citizens must not be throttled).
OTP_SEND_LIMIT_PER_HOUR = int(services.cfg("app", "otp_send_limit", "OTP_SEND_LIMIT", "5"))
OTP_MAX_ATTEMPTS = int(services.cfg("app", "otp_max_attempts", "OTP_MAX_ATTEMPTS", "5"))

# Uploads: accept PDF or JPEG up to the size the UI advertises.
MAX_UPLOAD_BYTES = int(services.cfg("app", "max_upload_bytes", "MAX_UPLOAD_BYTES",
                                    str(5 * 1024 * 1024)))


def _detect_doc_type(content):
    """Return 'pdf' or 'jpg' from magic bytes, else None (extension ignored)."""
    if content[:4] == b"%PDF":
        return "pdf"
    if content[:3] == b"\xff\xd8\xff":
        return "jpg"
    return None

BLOCKS = ["Sonari", "Rajapara", "Dhemaji Pathar", "Borgaon", "Namti", "Khelua"]

import logging
_logdir = "/var/log/sewasetu"
try:
    os.makedirs(_logdir, exist_ok=True)
    _fh = logging.FileHandler(os.path.join(_logdir, "sewasetu-app.log"))
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s in app: %(message)s"))
    app.logger.addHandler(_fh)
    app.logger.setLevel(logging.INFO)
except Exception:
    pass


def get_db():
    return services.get_db()


def put_db(conn):
    services.put_db(conn)


LOCK_THRESHOLD = int(services.cfg("app", "login_lock_threshold", "LOGIN_LOCK_THRESHOLD", "5"))
LOCK_MINUTES = int(services.cfg("app", "login_lock_minutes", "LOGIN_LOCK_MINUTES", "15"))


def can_access_application(row_mobile, app_id):
    """A citizen may see only their own application; admins see all; a
    just-submitted applicant may fetch their own receipt via a session grant."""
    if session.get("admin"):
        return True
    if session.get("portal_mobile") and session.get("portal_mobile") == row_mobile:
        return True
    if app_id in session.get("owned_app_ids", []):
        return True
    return False


def send_sms(mobile, text):
    try:
        requests.post(SMS_GATEWAY_URL + "/api/send",
                      json={"to": mobile, "text": text}, timeout=5)
    except Exception as e:
        app.logger.error("sms gateway error: %s" % e)


def deadline_remaining():
    delta = SCHEME_DEADLINE - services.now_ist()
    if delta.total_seconds() <= 0:
        return None
    return int(delta.total_seconds() // 3600)


def new_application_no():
    return "SSP" + services.now_ist().strftime("%y") + str(random.randint(100000, 999999))


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html", hours_left=deadline_remaining())


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact")
def contact():
    return render_template("info.html", title="Contact Us", paras=[
        "Department of Social Welfare, Government of Purvanchal, Sonapur District "
        "Office, Sonapur.",
        "For help with your application, visit your nearest Block Development "
        "Office, or call the pension help desk on 1800-000-000 (toll free, "
        "Monday to Saturday, 10am to 5pm).",
        "You can check your application status any time on the Status Portal "
        "using your mobile number."])


@app.route("/grievance")
def grievance():
    return render_template("info.html", title="Grievance Cell", paras=[
        "If your application has not been decided within the 15-day statutory "
        "period under the Right to Public Services Act, it stands approved "
        "automatically, and you may raise a grievance if it is not shown as "
        "approved.",
        "To file a grievance, visit your Block Development Office with your "
        "application number, or call the help desk on 1800-000-000.",
        "Grievances are acknowledged and tracked by the District Social Welfare "
        "Officer."])


@app.route("/rti")
def rti():
    return render_template("info.html", title="Right to Information", paras=[
        "Under the Right to Information Act, you may request information about "
        "your application or the Old Age Pension Scheme.",
        "Submit your RTI request in writing to the Public Information Officer, "
        "Department of Social Welfare, Sonapur District Office.",
        "Your application status is available immediately on the Status Portal "
        "without an RTI request."])


@app.route("/__gateway/", defaults={"subpath": ""})
@app.route("/__gateway/<path:subpath>")
def gateway_proxy(subpath):
    # Convenience proxy to the internal SMS gateway, so the OTP inbox is reachable
    # on the main site without opening a second port on the host. The gateway
    # itself runs only on the internal network.
    try:
        r = requests.get(SMS_GATEWAY_URL + "/" + subpath,
                         params=request.args, timeout=5)
        return (r.content, r.status_code,
                {"Content-Type": r.headers.get("Content-Type", "text/html")})
    except Exception as e:
        return ("SMS gateway unreachable: %s" % e, 502)


# ---------------------------------------------------------------------------
# Application flow: mobile -> OTP -> form steps -> upload -> declaration
# ---------------------------------------------------------------------------

@app.route("/apply", methods=["GET", "POST"])
def apply():
    if deadline_remaining() is None:
        flash("The application window for this scheme has closed.")
        return redirect(url_for("index"))
    if request.method == "POST":
        mobile = request.form.get("mobile", "").strip()
        captcha = request.form.get("captcha", "").strip()
        if len(mobile) != 10 or not mobile.isdigit():
            flash("Please enter a valid 10-digit mobile number.")
            return render_template("apply.html", captcha_q=make_captcha())
        # Captcha is now actually checked (it was generated but ignored).
        if str(session.get("captcha_answer")) != captcha:
            flash("The answer to the security question was incorrect. "
                  "Please try the new question below.")
            return render_template("apply.html", captcha_q=make_captcha())
        conn = get_db()
        cur = conn.cursor()
        # Per-mobile send rate limit (not global, so a month-end spike of
        # distinct citizens is unaffected).
        cur.execute("SELECT count(*) FROM otps WHERE mobile = %s AND created_at > %s",
                    (mobile, services.now_ist_naive() - timedelta(hours=1)))
        if cur.fetchone()[0] >= OTP_SEND_LIMIT_PER_HOUR:
            cur.close(); put_db(conn)
            flash("Too many OTP requests for this number. Please wait a little "
                  "while before requesting another OTP.")
            return render_template("apply.html", captcha_q=make_captcha())
        code = str(random.randint(100000, 999999))
        cur.execute("INSERT INTO otps (mobile, code, created_at) VALUES (%s, %s, %s)",
                    (mobile, code, services.now_ist_naive()))
        conn.commit()
        cur.close(); put_db(conn)
        send_sms(mobile, "Your Sewa Setu OTP is %s. Valid for 5 minutes." % code)
        session.permanent = True
        session["apply_mobile"] = mobile
        return redirect(url_for("verify"))
    return render_template("apply.html", captcha_q=make_captcha())


def make_captcha():
    a, b = random.randint(1, 9), random.randint(1, 9)
    session["captcha_answer"] = a + b
    return "%d + %d" % (a, b)


@app.route("/verify", methods=["GET", "POST"])
def verify():
    mobile = session.get("apply_mobile")
    if not mobile:
        return redirect(url_for("apply"))
    if request.method == "POST":
        code = request.form.get("otp", "").strip()
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT id, code, created_at, used, attempts FROM otps "
                    "WHERE mobile = %s ORDER BY id DESC LIMIT 1", (mobile,))
        row = cur.fetchone()
        if not row or row[3]:  # no OTP, or already used (single-use)
            cur.close(); put_db(conn)
            flash("Invalid OTP. Please request a new OTP.")
            return redirect(url_for("apply"))
        otp_id, otp_code, created_at, used, attempts = row
        if attempts >= OTP_MAX_ATTEMPTS:
            cur.close(); put_db(conn)
            flash("Too many incorrect attempts. Please request a new OTP.")
            return redirect(url_for("apply"))
        if (services.now_ist_naive() - created_at).total_seconds() > OTP_VALIDITY_SECONDS:
            cur.close(); put_db(conn)
            flash("OTP expired. Please request a new OTP.")
            return redirect(url_for("apply"))
        if otp_code == code:
            cur.execute("UPDATE otps SET used = TRUE WHERE id = %s", (otp_id,))
            conn.commit()
            cur.close(); put_db(conn)
            session["verified_mobile"] = mobile
            return redirect(url_for("form_step", step=1))
        cur.execute("UPDATE otps SET attempts = attempts + 1 WHERE id = %s", (otp_id,))
        conn.commit()
        cur.close(); put_db(conn)
        flash("Invalid OTP.")
    return render_template("verify.html", mobile=mobile)


@app.route("/form/<int:step>", methods=["GET", "POST"])
def form_step(step):
    if not session.get("verified_mobile"):
        flash("Session expired. Please verify your mobile number again.")
        return redirect(url_for("apply"))
    if step not in (1, 2, 3):
        abort(404)
    if request.method == "POST":
        data = session.get("form_data", {})
        for k, v in request.form.items():
            data[k] = v
        session["form_data"] = data
        if step < 3:
            return redirect(url_for("form_step", step=step + 1))
        return redirect(url_for("upload"))
    return render_template("form_step%d.html" % step,
                           data=session.get("form_data", {}), blocks=BLOCKS)


@app.route("/upload", methods=["GET", "POST"])
def upload():
    if not session.get("verified_mobile"):
        flash("Session expired. Please verify your mobile number again.")
        return redirect(url_for("apply"))
    if request.method == "POST":
        f = request.files.get("document")
        if f is None or f.filename == "":
            flash("Please choose your age-proof document (a PDF or JPG file).")
            return render_template("upload.html")
        content = f.read()
        if len(content) > MAX_UPLOAD_BYTES:
            flash("That file is larger than %d MB. Please upload a smaller PDF or "
                  "JPG (a clear photo of the document is fine)." % (MAX_UPLOAD_BYTES // (1024 * 1024)))
            return render_template("upload.html")
        ext = _detect_doc_type(content)  # by content, not by file extension
        if ext is None:
            flash("That file does not look like a PDF or JPG. Please upload your "
                  "age-proof document as a PDF or a JPG photo.")
            return render_template("upload.html")
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        # Generated name: never trust the user-supplied filename (path traversal).
        safe_name = "%s_%s.%s" % (session["verified_mobile"], uuid.uuid4().hex, ext)
        path = os.path.join(UPLOAD_DIR, safe_name)
        with open(path, "wb") as out:
            out.write(content)
        session["doc_path"] = path
        return redirect(url_for("declaration"))
    return render_template("upload.html")


@app.route("/declaration", methods=["GET", "POST"])
def declaration():
    if not session.get("verified_mobile"):
        flash("Session expired. Please verify your mobile number again.")
        return redirect(url_for("apply"))
    if request.method == "POST":
        return handle_submission()
    return render_template("declaration.html")


def handle_submission():
    # TODO: split this up some day. It grew. - RK, 09/2024
    mobile = session.get("verified_mobile")
    data = session.get("form_data", {})
    doc_path = session.get("doc_path", "")

    name = sanitize_name(data.get("applicant_name", ""))
    village = data.get("village", "").strip()
    block = data.get("block", "").strip()
    gender = data.get("gender", "")
    marital = data.get("marital_status", "")
    husband_name = data.get("husband_name", "")
    husband_employer = data.get("husband_employer", "")
    bank_account = data.get("bank_account", "").strip()
    ifsc = data.get("ifsc", "").strip().upper()
    dob_raw = data.get("dob", "").strip()

    missing = [label for value, label in [
        (name, "full name"), (dob_raw, "date of birth"), (village, "village/town"),
        (block, "block"), (bank_account, "bank account number")] if not value]
    if missing:
        flash("Please fill in your " + ", ".join(missing) +
              " before submitting. You can go back to the earlier steps to add them.")
        return redirect(url_for("form_step", step=1))

    if marital == "Widowed" and (not husband_name or not husband_employer):
        flash("For a widowed applicant, please provide the husband's name and "
              "his last employer.")
        return redirect(url_for("form_step", step=1))

    # Parse DD/MM/YYYY (the form's stated format); never silently swap day/month.
    try:
        dob = services.parse_dob(dob_raw)
    except ValueError:
        flash("Please enter your date of birth as DD/MM/YYYY (day first), "
              "for example 05/03/1960 for 5 March 1960.")
        return redirect(url_for("form_step", step=1))

    # Eligibility is judged on the date of application (today, IST).
    application_date = services.now_ist().date()
    if not services.is_eligible(dob, application_date, MIN_AGE):
        flash("To be eligible, the applicant must be at least %d years old on the "
              "date of application." % MIN_AGE)
        return redirect(url_for("form_step", step=1))

    if services.now_ist() > SCHEME_DEADLINE:
        flash("The application deadline has passed.")
        return redirect(url_for("index"))

    conn = get_db()
    cur = conn.cursor()

    # Fast-path duplicate check (ignores WITHDRAWN, which frees the number). The
    # unique index ux_app_mobile_active is the real guard against the race.
    cur.execute("SELECT count(*) FROM applications WHERE mobile = %s "
                "AND status <> 'WITHDRAWN'", (mobile,))
    if cur.fetchone()[0] > 0:
        cur.close(); put_db(conn)
        flash("An application already exists for this mobile number. "
              "Duplicate applications are not permitted.")
        return redirect(url_for("index"))

    new_id = None
    for attempt in range(5):  # regenerate on the (rare) application_no collision
        try:
            cur.execute("SAVEPOINT ins")
            cur.execute(
                """INSERT INTO applications
                   (application_no, applicant_name, mobile, dob, gender, marital_status,
                    husband_name, husband_employer, village, block, bank_account, ifsc,
                    doc_path, status, submitted_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING',%s)
                   RETURNING id""",
                (new_application_no(), name, mobile, dob, gender, marital, husband_name,
                 husband_employer, village, block, bank_account, ifsc, doc_path,
                 services.now_ist_naive()))
            new_id, app_no = cur.fetchone()[0], None
            cur.execute("SELECT application_no FROM applications WHERE id = %s", (new_id,))
            app_no = cur.fetchone()[0]
            break
        except psycopg2.IntegrityError as e:
            cur.execute("ROLLBACK TO SAVEPOINT ins")
            msg = str(e)
            if "ux_app_mobile_active" in msg:
                cur.close(); conn.rollback(); put_db(conn)
                flash("An application already exists for this mobile number. "
                      "Duplicate applications are not permitted.")
                return redirect(url_for("index"))
            # otherwise an application_no collision: loop and regenerate
    if new_id is None:
        cur.close(); conn.rollback(); put_db(conn)
        flash("We could not submit your application just now. Please try again.")
        return redirect(url_for("form_step", step=1))

    # status portal account; initial password is DOB (DDMMYYYY) per dept.
    # circular, but stored as a salted bcrypt hash (not plaintext/unsalted).
    portal_pass = dob.strftime("%d%m%Y")
    cur.execute("SELECT count(*) FROM portal_users WHERE mobile = %s", (mobile,))
    if cur.fetchone()[0] == 0:
        cur.execute("INSERT INTO portal_users (mobile, password_hash) VALUES (%s,%s)",
                    (mobile, services.hash_password(portal_pass)))
    conn.commit()

    # Read the fields, then RELEASE the DB connection before the slow PDF work
    # so the pool is not held during rendering (the month-end exhaustion cause).
    fields = fetch_ack_fields(cur, new_id)
    cur.close(); put_db(conn)

    app.logger.info("generating acknowledgment pdf application=%d" % new_id)
    pdf_bytes = render_acknowledgment(fields)
    ack_dir = os.path.join(UPLOAD_DIR, "ack")
    os.makedirs(ack_dir, exist_ok=True)
    with open(os.path.join(ack_dir, "%d.pdf" % new_id), "wb") as out:
        out.write(pdf_bytes)

    session.pop("form_data", None)
    session.pop("doc_path", None)
    session.pop("verified_mobile", None)
    # Let the applicant download their own receipt from the confirmation page
    # before logging in, without exposing it to anyone else.
    owned = session.get("owned_app_ids", [])
    owned.append(new_id)
    session["owned_app_ids"] = owned
    send_sms(mobile, "Sewa Setu: application %s received. Track at the status portal "
                     "with mobile no. and password (DOB as DDMMYYYY)." % app_no)
    return render_template("confirmation.html", app_no=app_no, app_id=new_id)


ACK_FIELDS = ["application_no", "applicant_name", "mobile", "dob", "village",
              "block", "bank_account", "ifsc", "submitted_at", "status"]


def fetch_ack_fields(cur, app_id):
    cur.execute("SELECT application_no, applicant_name, mobile, dob, village, block, "
                "bank_account, ifsc, submitted_at, status FROM applications WHERE id = %s",
                (app_id,))
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip(ACK_FIELDS, row))


def render_acknowledgment(fields):
    """Build the acknowledgment PDF from a plain dict. Pure: holds NO database
    connection, so the slow PDF work can run after the connection is released."""
    pdf = FPDF()
    # Embed Unicode fonts so Indic names render instead of printing "?".
    pdf.add_font("NotoBengali", "", os.path.join(FONT_DIR, "NotoSansBengali-Regular.ttf"), uni=True)
    pdf.add_font("NotoDeva", "", os.path.join(FONT_DIR, "NotoSansDevanagari-Regular.ttf"), uni=True)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, "GOVERNMENT OF PURVANCHAL", ln=1, align="C")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, "Department of Social Welfare", ln=1, align="C")
    pdf.cell(0, 8, "Old Age Pension Scheme - Acknowledgment", ln=1, align="C")
    pdf.ln(4)
    # Letterhead rule (two thin lines; the old 2,000-iteration loop was the
    # month-end CPU hog and is gone).
    pdf.set_line_width(0.4)
    pdf.line(10, 12, 200, 12)
    pdf.line(10, 285, 200, 285)
    labels = ["Application No", "Applicant Name", "Mobile", "Date of Birth",
              "Village", "Block", "Bank Account", "IFSC", "Submitted At", "Status"]
    for label, key in zip(labels, ACK_FIELDS):
        val = fields.get(key)
        sval = "" if val is None else str(val)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(60, 8, label, border=1)
        pdf.set_font(pdf_font_for(sval), "", 10)
        pdf.cell(0, 8, sval, border=1, ln=1)
    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 9)
    pdf.multi_cell(0, 5, "This is a computer generated acknowledgment. Processing SLA "
                         "as per the Purvanchal Right to Public Services Act applies.")
    return bytes(pdf.output())


# ---------------------------------------------------------------------------
# Status portal (citizen login)
# ---------------------------------------------------------------------------

@app.route("/status", methods=["GET", "POST"])
def status_login():
    if request.method == "POST":
        mobile = request.form.get("mobile", "").strip()
        password = request.form.get("password", "")
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT password_hash, failed_attempts, locked_until "
                    "FROM portal_users WHERE mobile = %s", (mobile,))
        row = cur.fetchone()
        now = services.now_ist_naive()

        if row and row[2] and row[2] > now:
            cur.close(); put_db(conn)
            flash("This account is temporarily locked after several failed "
                  "attempts. Please try again later or reset your password.")
            return render_template("status_login.html")

        if row and services.verify_password(row[0], password):
            # Success: clear lockout and transparently upgrade legacy hashes.
            if services.needs_rehash(row[0]):
                cur.execute("UPDATE portal_users SET password_hash = %s WHERE mobile = %s",
                            (services.hash_password(password), mobile))
            cur.execute("UPDATE portal_users SET failed_attempts = 0, locked_until = NULL "
                        "WHERE mobile = %s", (mobile,))
            conn.commit()
            cur.execute("SELECT id FROM applications WHERE mobile = %s "
                        "ORDER BY submitted_at DESC LIMIT 1", (mobile,))
            r = cur.fetchone()
            cur.close(); put_db(conn)
            session["logged_in"] = True
            session["portal_mobile"] = mobile
            if r:
                return redirect(url_for("view_application", app_id=r[0]))
            flash("No application found for this mobile number.")
            return redirect(url_for("status_login"))

        if row:
            # Wrong password: count the failure and lock after the threshold.
            attempts = row[1] + 1
            locked = now + timedelta(minutes=LOCK_MINUTES) if attempts >= LOCK_THRESHOLD else None
            cur.execute("UPDATE portal_users SET failed_attempts = %s, locked_until = %s "
                        "WHERE mobile = %s", (attempts, locked, mobile))
            conn.commit()
        cur.close(); put_db(conn)
        flash("Incorrect mobile number or password. Please check and try again, "
              "or use 'Forgot password?' below.")
    return render_template("status_login.html")


@app.route("/application/<int:app_id>")
def view_application(app_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT application_no, applicant_name, mobile, dob, village, block, "
                "bank_account, ifsc, status, submitted_at, decided_at "
                "FROM applications WHERE id = %s", (app_id,))
    row = cur.fetchone()
    cur.close(); put_db(conn)
    if not row:
        abort(404)
    if not can_access_application(row[2], app_id):
        if session.get("logged_in"):
            abort(403)
        flash("Please login to view application status.")
        return redirect(url_for("status_login"))
    return render_template("application.html", a=row, app_id=app_id,
                           status_label=services.status_label(row[8]))


EVALS_PATH = os.environ.get(
    "EVALS_RESULTS", os.path.join(os.path.dirname(BASE_DIR), "evals", "results.json"))


@app.route("/healthz")
def healthz():
    """Public liveness probe: process is up and which commit is running."""
    return jsonify({
        "status": "ok",
        "git_sha": os.environ.get("GIT_SHA", "unknown"),
        "time": services.now_ist().isoformat(timespec="seconds"),
    })


@app.route("/evals")
def evals_dashboard():
    """Public, read-only dashboard of the latest evaluation run."""
    data = None
    try:
        with open(EVALS_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = None
    return render_template("evals.html", data=data)


@app.route("/account/mcp-token")
def mcp_token():
    """Issue the logged-in citizen a bearer token for the Citizen MCP server."""
    mobile = session.get("portal_mobile")
    if not session.get("logged_in") or not mobile:
        flash("Please login to get an access token.")
        return redirect(url_for("status_login"))
    token = services.issue_citizen_token(mobile)
    return jsonify({
        "token": token,
        "token_type": "Bearer",
        "expires_in": services.CITIZEN_TOKEN_TTL,
        "mcp_endpoint": "/mcp/citizen/",
        "usage": "Send header 'Authorization: Bearer <token>' to the Citizen MCP server.",
    })


@app.route("/application/<int:app_id>/manage", methods=["GET", "POST"])
def manage_application(app_id):
    """OTP-verified 'correct or withdraw my PENDING application' (owner only)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT mobile, status, applicant_name, village, block, bank_account, "
                "ifsc FROM applications WHERE id = %s", (app_id,))
    row = cur.fetchone()
    if not row:
        cur.close(); put_db(conn)
        abort(404)
    mobile = row[0]
    if session.get("portal_mobile") != mobile:   # must be the logged-in owner
        cur.close(); put_db(conn)
        abort(403)
    if row[1] != "PENDING":
        cur.close(); put_db(conn)
        flash("Only a pending application can be corrected or withdrawn.")
        return redirect(url_for("view_application", app_id=app_id))

    if request.method == "GET":
        cur.execute("SELECT count(*) FROM otps WHERE mobile = %s AND created_at > %s",
                    (mobile, services.now_ist_naive() - timedelta(hours=1)))
        if cur.fetchone()[0] < OTP_SEND_LIMIT_PER_HOUR:
            code = str(random.randint(100000, 999999))
            cur.execute("INSERT INTO otps (mobile, code, created_at) VALUES (%s,%s,%s)",
                        (mobile, code, services.now_ist_naive()))
            conn.commit()
            send_sms(mobile, "Your Sewa Setu OTP to change your application is %s. "
                             "Valid for 5 minutes." % code)
        cur.close(); put_db(conn)
        a = {"applicant_name": row[2], "village": row[3], "block": row[4],
             "bank_account": row[5], "ifsc": row[6]}
        return render_template("manage.html", app_id=app_id, a=a, blocks=BLOCKS)

    # POST: verify the OTP first.
    code = request.form.get("otp", "").strip()
    cur.execute("SELECT id, code, created_at, used, attempts FROM otps "
                "WHERE mobile = %s ORDER BY id DESC LIMIT 1", (mobile,))
    o = cur.fetchone()
    valid = (o and not o[3] and o[4] < OTP_MAX_ATTEMPTS
             and (services.now_ist_naive() - o[2]).total_seconds() <= OTP_VALIDITY_SECONDS
             and o[1] == code)
    if not valid:
        if o and not o[3]:
            cur.execute("UPDATE otps SET attempts = attempts + 1 WHERE id = %s", (o[0],))
            conn.commit()
        cur.close(); put_db(conn)
        flash("Invalid or expired OTP. Please try again.")
        return redirect(url_for("manage_application", app_id=app_id))
    cur.execute("UPDATE otps SET used = TRUE WHERE id = %s", (o[0],))
    conn.commit()
    cur.close()

    actor = "citizen:%s" % mobile
    try:
        if request.form.get("action") == "withdraw":
            services.withdraw_application(conn, app_id, actor)
            put_db(conn)
            flash("Your application has been withdrawn. You may submit a fresh "
                  "application if you wish.")
            return redirect(url_for("index"))
        services.correct_application(conn, app_id, actor, request.form.to_dict())
        put_db(conn)
        flash("Your application details have been updated.")
        return redirect(url_for("view_application", app_id=app_id))
    except services.DecisionError as e:
        conn.rollback(); put_db(conn)
        flash("That change could not be made: %s." % e)
        return redirect(url_for("view_application", app_id=app_id))


@app.route("/ack/<int:app_id>.pdf")
def ack_pdf(app_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT mobile FROM applications WHERE id = %s", (app_id,))
    r = cur.fetchone()
    if not r:
        cur.close(); put_db(conn)
        abort(404)
    if not can_access_application(r[0], app_id):
        cur.close(); put_db(conn)
        if session.get("logged_in"):
            abort(403)
        flash("Please login to download your acknowledgment.")
        return redirect(url_for("status_login"))
    path = os.path.join(UPLOAD_DIR, "ack", "%d.pdf" % app_id)
    if os.path.exists(path):
        cur.close(); put_db(conn)
        return send_file(path, mimetype="application/pdf")
    # Read fields, release the connection, THEN render (no connection held).
    fields = fetch_ack_fields(cur, app_id)
    cur.close(); put_db(conn)
    data = render_acknowledgment(fields)
    return send_file(io.BytesIO(data), mimetype="application/pdf")


@app.route("/status/reset", methods=["GET", "POST"])
def reset_password():
    """Step 1 of a safe reset: send an OTP to the account's mobile (no password
    change here, and no account enumeration)."""
    if request.method == "POST":
        mobile = request.form.get("mobile", "").strip()
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM portal_users WHERE mobile = %s", (mobile,))
        exists = cur.fetchone() is not None
        allowed = True
        if exists:
            cur.execute("SELECT count(*) FROM otps WHERE mobile = %s AND created_at > %s",
                        (mobile, services.now_ist_naive() - timedelta(hours=1)))
            allowed = cur.fetchone()[0] < OTP_SEND_LIMIT_PER_HOUR
            if allowed:
                code = str(random.randint(100000, 999999))
                cur.execute("INSERT INTO otps (mobile, code, created_at) VALUES (%s,%s,%s)",
                            (mobile, code, services.now_ist_naive()))
                conn.commit()
                send_sms(mobile, "Your Sewa Setu password-reset OTP is %s. "
                                 "Valid for 5 minutes." % code)
        cur.close(); put_db(conn)
        session["reset_mobile"] = mobile
        # Same message whether or not the account exists (no enumeration).
        flash("If that mobile number has an account, we have sent an OTP to it. "
              "Enter the OTP and your new password below.")
        return redirect(url_for("reset_verify"))
    return render_template("reset.html")


@app.route("/status/reset/verify", methods=["GET", "POST"])
def reset_verify():
    """Step 2: verify the OTP and set a new password (bcrypt)."""
    mobile = session.get("reset_mobile")
    if not mobile:
        return redirect(url_for("reset_password"))
    if request.method == "POST":
        code = request.form.get("otp", "").strip()
        new_password = request.form.get("new_password", "")
        if len(new_password) < 6:
            flash("Your new password must be at least 6 characters.")
            return render_template("reset_verify.html", mobile=mobile)
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT id, code, created_at, used, attempts FROM otps "
                    "WHERE mobile = %s ORDER BY id DESC LIMIT 1", (mobile,))
        row = cur.fetchone()
        ok = False
        if row and not row[3] and row[4] < OTP_MAX_ATTEMPTS and \
                (services.now_ist_naive() - row[2]).total_seconds() <= OTP_VALIDITY_SECONDS \
                and row[1] == code:
            cur.execute("UPDATE otps SET used = TRUE WHERE id = %s", (row[0],))
            cur.execute("UPDATE portal_users SET password_hash = %s, failed_attempts = 0, "
                        "locked_until = NULL WHERE mobile = %s",
                        (services.hash_password(new_password), mobile))
            conn.commit()
            ok = True
        elif row:
            cur.execute("UPDATE otps SET attempts = attempts + 1 WHERE id = %s", (row[0],))
            conn.commit()
        cur.close(); put_db(conn)
        if ok:
            session.pop("reset_mobile", None)
            flash("Your password has been reset. Please log in with your new password.")
            return redirect(url_for("status_login"))
        flash("Invalid or expired OTP. Please try again.")
    return render_template("reset_verify.html", mobile=mobile)


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        user = request.form.get("username", "")
        pw = request.form.get("password", "")
        if ADMIN_PASSWORD and user == ADMIN_USERNAME and \
                hmac.compare_digest(pw, ADMIN_PASSWORD):
            session["logged_in"] = True
            session["admin"] = True
            return redirect(url_for("admin_dashboard"))
        flash("Invalid credentials.")
    return render_template("admin_login.html")


@app.route("/admin/dashboard")
def admin_dashboard():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT status, count(*) FROM applications GROUP BY status")
    by_status = cur.fetchall()
    cur.execute("SELECT count(*) FROM applications WHERE status = 'PENDING' "
                "AND submitted_at < %s", (services.now_ist_naive() - timedelta(days=SLA_DAYS),))
    overdue = cur.fetchone()[0]
    cur.execute("SELECT block, count(*) FROM applications WHERE status = 'PENDING' "
                "GROUP BY block ORDER BY count(*) DESC")
    by_block = cur.fetchall()
    cur.close(); put_db(conn)
    return render_template("admin_dashboard.html", by_status=by_status,
                           overdue=overdue, by_block=by_block, sla=SLA_DAYS)


@app.route("/admin/applications")
def admin_list():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    status = request.args.get("status", "PENDING")
    page = int(request.args.get("page", 1))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, application_no, applicant_name, mobile, block, status, "
                "submitted_at FROM applications WHERE status = %s "
                "ORDER BY submitted_at ASC LIMIT 50 OFFSET %s",
                (status, (page - 1) * 50))
    rows = cur.fetchall()
    cur.close(); put_db(conn)
    return render_template("admin_list.html", rows=rows, status=status, page=page)


@app.route("/admin/application/<int:app_id>")
def admin_view(app_id):
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT application_no, applicant_name, mobile, dob, gender, "
                "marital_status, village, block, bank_account, ifsc, doc_path, "
                "status, submitted_at, decided_at, decided_by "
                "FROM applications WHERE id = %s", (app_id,))
    row = cur.fetchone()
    cur.close(); put_db(conn)
    if not row:
        abort(404)
    return render_template("admin_view.html", a=row, app_id=app_id)


@app.route("/admin/approve/<int:app_id>", methods=["POST"])
def admin_approve(app_id):
    if not session.get("admin"):
        abort(403)
    conn = get_db()
    try:
        services.approve_application(conn, app_id, ADMIN_USERNAME,
                                     request.form.get("reason"))
        flash("Application approved.")
    except services.DecisionError:
        flash("Application could not be approved (already decided?).")
    finally:
        put_db(conn)
    return redirect(url_for("admin_list"))


@app.route("/admin/reject/<int:app_id>", methods=["POST"])
def admin_reject(app_id):
    if not session.get("admin"):
        abort(403)
    conn = get_db()
    try:
        services.reject_application(conn, app_id, ADMIN_USERNAME,
                                    request.form.get("reason"))
        flash("Application rejected.")
    except services.DecisionError:
        flash("Application could not be rejected (already decided?).")
    finally:
        put_db(conn)
    return redirect(url_for("admin_list"))


# ---------------------------------------------------------------------------
# Unused / legacy
# ---------------------------------------------------------------------------

def export_to_excel(rows):
    # Was used for the monthly disbursement report before eKosh integration.
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["application_no", "name", "account", "ifsc", "amount"])
    for r in rows:
        writer.writerow(list(r) + ["250"])
    return out.getvalue()


def old_payment_gateway_callback(txn):
    # retained for reference; eChallan integration was descoped in Phase 2
    status = txn.get("STATUS")
    if status == "0300":
        return "SUCCESS"
    elif status == "0399":
        return "FAILED"
    return "PENDING"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=False)
