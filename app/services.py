# -*- coding: utf-8 -*-
"""Sewa Setu service layer.

Business logic shared by the web routes and (later) the MCP servers, so
validation, authorization, Unicode handling and the RTPS deemed-approval rule
exist in exactly one place. Dependency-light on purpose: no Flask import, so a
cron job or an MCP server can use it directly.
"""
import os
import re
import hashlib
import unicodedata
import configparser
from datetime import datetime, timedelta, timezone

import bcrypt
import psycopg2

# Longest applicant name we store; fits the applications.applicant_name
# VARCHAR(100) column. Counted in characters, not bytes.
NAME_MAXLEN = 100


def hash_password(password):
    """Salted bcrypt hash for new/updated passwords."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def _is_bcrypt(stored):
    return bool(stored) and stored.startswith(("$2a$", "$2b$", "$2y$"))


def verify_password(stored, password):
    """Verify against a bcrypt hash or a legacy unsalted SHA-256 hex digest.

    Keeps pre-existing citizens (password = DOB, SHA-256) able to log in while
    we migrate them to bcrypt on their next successful login."""
    if not stored:
        return False
    if _is_bcrypt(stored):
        try:
            return bcrypt.checkpw(password.encode("utf-8"), stored.encode("ascii"))
        except ValueError:
            return False
    return hashlib.sha256(password.encode("utf-8")).hexdigest() == stored


def needs_rehash(stored):
    """True if the stored hash is the legacy (unsalted SHA-256) form."""
    return not _is_bcrypt(stored)


def parse_dob(raw):
    """Parse a date of birth as DD/MM/YYYY (the form's stated format) or ISO.

    The old parser tried %m/%d/%Y first, silently swapping any day <= 12. This
    is day-first and never swaps: an impossible date (e.g. 05/13/1960) raises
    ValueError instead of being reinterpreted.
    """
    if raw is None:
        raise ValueError("date of birth is required")
    raw = str(raw).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError("invalid date of birth")


def age_on(dob, on_date):
    """Age in whole years on a given date (used: age on the application date)."""
    return on_date.year - dob.year - ((on_date.month, on_date.day) < (dob.month, dob.day))


def is_eligible(dob, on_date, min_age):
    return age_on(dob, on_date) >= min_age


# Plain-language labels shown to citizens. A deemed approval under the RTPS Act
# is a real approval and must read as one; raw enum codes never reach the UI.
STATUS_LABELS = {
    "PENDING": "Under process",
    "APPROVED": "Approved",
    "DEEMED_APPROVED": "Approved (deemed under RTPS Act)",
    "REJECTED": "Rejected",
    "WITHDRAWN": "Withdrawn",
}


def status_label(status):
    """Human-readable status for the citizen-facing pages."""
    return STATUS_LABELS.get(status, status)


# ---- MCP bearer-token identity -------------------------------------------
# Citizen tokens are signed (so the server need not keep state) and carry the
# authenticated mobile. Admin access uses a shared secret from the environment.
import hmac  # noqa: E402  (local, keeps top of file dependency-light)
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired  # noqa: E402

CITIZEN_TOKEN_TTL = 24 * 3600  # seconds


class AuthError(Exception):
    """Raised when an MCP caller is unauthenticated or unauthorized."""


def _citizen_serializer():
    secret = cfg("app", "secret_key", "SECRET_KEY")
    if not secret:
        raise AuthError("server is missing SECRET_KEY; citizen MCP disabled")
    return URLSafeTimedSerializer(secret, salt="mcp-citizen")


def issue_citizen_token(mobile):
    """Mint a signed citizen token (issue after OTP verification)."""
    return _citizen_serializer().dumps({"mobile": str(mobile)})


def verify_citizen_token(token, max_age=CITIZEN_TOKEN_TTL):
    """Return the mobile a citizen token authenticates, or raise AuthError."""
    try:
        data = _citizen_serializer().loads(token, max_age=max_age)
    except SignatureExpired:
        raise AuthError("citizen token expired")
    except BadSignature:
        raise AuthError("invalid citizen token")
    mobile = (data or {}).get("mobile")
    if not mobile:
        raise AuthError("citizen token has no subject")
    return mobile


def admin_mcp_token_valid(token):
    """Constant-time check of the admin MCP shared secret."""
    expected = cfg("app", "admin_mcp_token", "ADMIN_MCP_TOKEN")
    if not expected or not token:
        return False
    return hmac.compare_digest(str(token), str(expected))


def sanitize_name(value, maxlen=NAME_MAXLEN):
    """Clean a free-text name WITHOUT corrupting multi-byte scripts.

    The old sanitize() sliced UTF-8 *bytes* to 20, cutting Assamese/Bengali
    names mid-character (-> U+FFFD / "?") and Latin names at 20 chars. This
    trims and collapses whitespace, NFC-normalises, and truncates by
    characters, so Indic names survive intact.
    """
    if value is None:
        return ""
    value = unicodedata.normalize("NFC", str(value)).strip()
    value = re.sub(r"\s+", " ", value)
    return value[:maxlen]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# India Standard Time. The deployment container runs in UTC and the stored
# timestamps are IST wall-clock, so all SLA/deadline maths is done in IST.
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist():
    return datetime.now(IST)


def now_ist_naive():
    """Current IST wall-clock as a naive datetime, matching stored columns."""
    return datetime.now(IST).replace(tzinfo=None)


def to_ist_naive(dt):
    """Normalise a datetime to naive IST wall-clock (matching stored columns)."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(IST).replace(tzinfo=None)
    return dt


# ---------------------------------------------------------------------------
# Configuration (env first, then config/app.ini). Secrets come from the
# environment in production; the ini only carries non-secret defaults.
# ---------------------------------------------------------------------------
_ini = configparser.ConfigParser()
_ini.read(os.path.join(BASE_DIR, "config", "app.ini"))


def cfg(section, key, env=None, default=None):
    if env and os.environ.get(env) not in (None, ""):
        return os.environ[env]
    if _ini.has_option(section, key):
        return _ini.get(section, key)
    return default


def _conn_args():
    """libpq connection args: a DSN string if DATABASE_URL is set, else kwargs."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return (url,), {}
    return (), dict(
        host=cfg("database", "host", "DB_HOST", "db"),
        port=cfg("database", "port", "DB_PORT", "5432"),
        dbname=cfg("database", "name", "DB_NAME", "sewasetu"),
        user=cfg("database", "user", "DB_USER", "sewasetu"),
        password=cfg("database", "password", "DB_PASSWORD", ""),
    )


def get_conn():
    """A standalone connection (for scripts/migrations, not the web pool)."""
    args, kw = _conn_args()
    return psycopg2.connect(*args, **kw)


# ---------------------------------------------------------------------------
# Connection pool for the web app. One connection per request was opened and
# held during slow PDF work, exhausting Postgres at month-end; a bounded pool
# plus releasing the connection before slow work is the fix.
# ---------------------------------------------------------------------------
_POOL = None


def _ensure_pool():
    global _POOL
    if _POOL is None:
        from psycopg2.pool import ThreadedConnectionPool
        minc = int(cfg("database", "pool_min", "DB_POOL_MIN", "1"))
        maxc = int(cfg("database", "pool_max", "DB_POOL_MAX", "10"))
        args, kw = _conn_args()
        _POOL = ThreadedConnectionPool(minc, maxc, *args, **kw)
    return _POOL


def get_db(timeout=5.0, interval=0.01):
    """Check out a pooled connection, waiting up to ``timeout`` seconds for one
    to free up. This turns the bounded pool into a queue: a month-end surge
    beyond the pool size waits briefly instead of erroring, while Postgres never
    sees more than ``DB_POOL_MAX`` connections per worker."""
    import time as _time
    from psycopg2.pool import PoolError
    pool = _ensure_pool()
    deadline = _time.time() + timeout
    while True:
        try:
            return pool.getconn()
        except PoolError:
            if _time.time() >= deadline:
                raise
            _time.sleep(interval)


def put_db(conn):
    if conn is None or _POOL is None:
        return
    from psycopg2.pool import PoolError
    try:
        _POOL.putconn(conn)
    except PoolError:
        # Under heavy churn ThreadedConnectionPool can lose track of a
        # connection's bookkeeping. Never let that surface as a request error:
        # close the connection ourselves so it is not leaked.
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def sla_days():
    return int(cfg("pension", "sla_days", "SLA_DAYS", "15"))


def session_lifetime():
    # Long enough for an elderly user to complete the multi-step form.
    return int(cfg("app", "session_lifetime", "SESSION_LIFETIME", "3600"))


def mcp_allowed_hosts():
    """Return (allowed_hosts, allowed_origins) for MCP DNS-rebinding protection.

    The MCP SDK's default (``host=127.0.0.1``) allows only localhost, so behind
    a real domain every request is rejected with 421 "Invalid Host header". We
    keep DNS-rebinding protection ON but add the deployment's own host
    (``SITE_ADDRESS``) and any extra hosts (``MCP_ALLOWED_HOSTS``, comma-sep),
    alongside the internal names used by container health checks and the docker
    network. Each host is allowed bare and with any port (``host:*``), since
    Caddy may or may not forward the ``:443`` suffix.
    """
    hosts = {"127.0.0.1", "localhost", "[::1]", "app", "app:8000",
             "127.0.0.1:*", "localhost:*", "[::1]:*", "app:*"}
    origins = {"http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*",
               "https://127.0.0.1:*", "https://localhost:*"}
    site = cfg("app", "site_address", "SITE_ADDRESS", "") or ""
    extra = cfg("app", "mcp_allowed_hosts", "MCP_ALLOWED_HOSTS", "") or ""
    for raw in [site] + extra.split(","):
        raw = raw.strip()
        if not raw or raw.startswith(":"):   # ":80"/":443" local-bind form: no host
            continue
        h = raw.split("://", 1)[-1].split("/", 1)[0]          # strip scheme + path
        host_only = h.rsplit(":", 1)[0] if (":" in h and not h.endswith("]")) else h
        for candidate in {h, host_only}:
            if not candidate:
                continue
            hosts.update([candidate, candidate + ":*"])
            origins.update(["https://" + candidate, "https://" + candidate + ":*",
                            "http://" + candidate, "http://" + candidate + ":*"])
    return sorted(hosts), sorted(origins)


def scheme_deadline():
    """The application window close instant, timezone-aware in IST.

    Config gives a date (YYYY-MM-DD) for the last day the window is open; the
    window closes at midnight IST at the END of that day. A legacy
    'YYYY-MM-DD HH:MM' value is still accepted (interpreted in IST)."""
    raw = cfg("pension", "scheme_deadline", "SCHEME_DEADLINE", "2026-10-31").strip()
    try:
        d = datetime.strptime(raw, "%Y-%m-%d").date()
        return datetime(d.year, d.month, d.day, tzinfo=IST) + timedelta(days=1)
    except ValueError:
        return datetime.strptime(raw, "%Y-%m-%d %H:%M").replace(tzinfo=IST)


# ---------------------------------------------------------------------------
# RTPS deemed approval (top-5 #1)
# ---------------------------------------------------------------------------
def audit(conn, application_id, action, actor, reason=None):
    cur = conn.cursor()
    cur.execute("INSERT INTO audit_log (application_id, action, actor, reason, at) "
                "VALUES (%s,%s,%s,%s,%s)",
                (application_id, action, actor, reason, now_ist_naive()))
    cur.close()


class DecisionError(Exception):
    """Raised when an application cannot be decided (e.g. not PENDING)."""


def _decide(conn, app_id, new_status, actor, reason):
    if not actor:
        raise DecisionError("a decision maker is required")
    cur = conn.cursor()
    cur.execute("UPDATE applications SET status=%s, decided_at=%s, decided_by=%s "
                "WHERE id=%s AND status='PENDING' RETURNING id",
                (new_status, now_ist_naive(), actor, app_id))
    updated = cur.fetchone()
    cur.close()
    if not updated:
        raise DecisionError("application not found or not PENDING")
    audit(conn, app_id, new_status, actor, reason)
    conn.commit()
    return True


def approve_application(conn, app_id, actor, reason=None):
    return _decide(conn, app_id, "APPROVED", actor, reason)


def reject_application(conn, app_id, actor, reason=None):
    return _decide(conn, app_id, "REJECTED", actor, reason)


CORRECTABLE_FIELDS = ("applicant_name", "village", "block", "bank_account", "ifsc")


def withdraw_application(conn, app_id, actor, reason="citizen withdrawal"):
    cur = conn.cursor()
    cur.execute("UPDATE applications SET status='WITHDRAWN', withdrawn_at=%s "
                "WHERE id=%s AND status='PENDING' RETURNING id",
                (now_ist_naive(), app_id))
    ok = cur.fetchone()
    cur.close()
    if not ok:
        raise DecisionError("only a PENDING application can be withdrawn")
    audit(conn, app_id, "WITHDRAWN", actor, reason)
    conn.commit()
    return True


def correct_application(conn, app_id, actor, fields):
    """Correct whitelisted fields on a PENDING application; audited."""
    updates = {k: fields.get(k) for k in CORRECTABLE_FIELDS
               if fields.get(k) not in (None, "")}
    if not updates:
        raise DecisionError("no correctable fields provided")
    if "applicant_name" in updates:
        updates["applicant_name"] = sanitize_name(updates["applicant_name"])
    cur = conn.cursor()
    cur.execute("SELECT status FROM applications WHERE id=%s", (app_id,))
    row = cur.fetchone()
    if not row:
        cur.close()
        raise DecisionError("application not found")
    if row[0] != "PENDING":
        cur.close()
        raise DecisionError("only a PENDING application can be corrected")
    cols = list(updates)  # keys are from the fixed whitelist -> safe to inline
    set_clause = ", ".join(c + " = %s" for c in cols)
    cur.execute("UPDATE applications SET " + set_clause + " WHERE id=%s",
                [updates[c] for c in cols] + [app_id])
    cur.close()
    audit(conn, app_id, "CORRECTED", actor, ", ".join(cols))
    conn.commit()
    return updates


def repair_names(conn, dry_run=False):
    """Repair/flag names damaged by the old byte-truncating sanitize().

    - Mojibake rows (double-encoded, >20 bytes) are EXACTLY reversible
      (latin-1 -> utf-8); repair the encoding and flag for re-verification
      (they are still truncated).
    - Latin names cut at exactly 20 chars and Indic names at the ~20-byte
      boundary are flagged for re-verification. Names are NEVER invented.
    Idempotent. Returns counts and the mojibake before/after list.
    """
    cur = conn.cursor()
    cur.execute("SELECT id, applicant_name FROM applications "
                "WHERE octet_length(applicant_name) > 20")
    before_after = []
    for aid, name in cur.fetchall():
        try:
            dec = name.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue  # not exactly reversible -> leave for manual review
        before_after.append({"id": aid, "before": name, "after": dec})
        if not dry_run:
            cur.execute("UPDATE applications SET applicant_name=%s, name_review=TRUE, "
                        "name_review_reason='mojibake-truncated' WHERE id=%s", (dec, aid))

    latin_sql = (r"applicant_name !~ '[^\x01-\x7f]' AND length(applicant_name)=20 "
                 "AND NOT name_review")
    indic_sql = (r"applicant_name ~ '[^\x01-\x7f]' "
                 "AND octet_length(applicant_name) BETWEEN 18 AND 20 AND NOT name_review")
    cur.execute("SELECT count(*) FROM applications WHERE " + latin_sql)
    flagged_latin = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM applications WHERE " + indic_sql)
    flagged_indic = cur.fetchone()[0]
    if not dry_run:
        cur.execute("UPDATE applications SET name_review=TRUE, "
                    "name_review_reason='latin-truncated-20' WHERE " + latin_sql)
        cur.execute("UPDATE applications SET name_review=TRUE, "
                    "name_review_reason='indic-truncated' WHERE " + indic_sql)
        conn.commit()
    cur.close()
    return {"mojibake_repaired": len(before_after),
            "flagged_latin": flagged_latin,
            "flagged_indic": flagged_indic,
            "flagged_total": len(before_after) + flagged_latin + flagged_indic,
            "before_after": before_after}


def run_deemed_approval(conn, now=None, dry_run=False, sla=None, sms=None):
    """Approve PENDING applications whose 15-day RTPS window has elapsed.

    - decided_at is set to the SLA expiry (submitted_at + sla days), i.e. the
      moment approval legally occurred, NOT when this job happens to run. That
      makes a late catch-up run assign the correct historical date.
    - Idempotent: only PENDING rows are touched, so re-runs are no-ops.
    - dry_run reports the count/ids that WOULD be approved without writing.
    Returns {count, ids, applications:[{id, application_no, mobile}]}.
    """
    if now is None:
        now = now_ist()
    if sla is None:
        sla = sla_days()
    cutoff = to_ist_naive(now) - timedelta(days=sla)

    min_age = int(cfg("pension", "min_age", "MIN_AGE", "60"))
    cur = conn.cursor()
    cur.execute("SELECT id, application_no, mobile, submitted_at, dob FROM applications "
                "WHERE status = 'PENDING' AND submitted_at < %s ORDER BY id", (cutoff,))
    rows = cur.fetchall()

    eligible, flagged = [], []
    for aid, app_no, mobile, submitted_at, dob in rows:
        # Deemed approval applies only to eligible applications; an overdue but
        # under-age row is flagged for the DC, never silently approved.
        if dob is not None and not is_eligible(dob, submitted_at.date(), min_age):
            flagged.append({"id": aid, "application_no": app_no, "mobile": mobile})
        else:
            eligible.append((aid, app_no, mobile, submitted_at))

    result = {"count": len(eligible),
              "ids": [e[0] for e in eligible],
              "applications": [{"id": e[0], "application_no": e[1], "mobile": e[2]}
                               for e in eligible],
              "flagged_ineligible": flagged}
    if dry_run or not eligible:
        cur.close()
        return result

    approved = []
    for aid, app_no, mobile, submitted_at in eligible:
        decided_at = submitted_at + timedelta(days=sla)
        cur.execute("UPDATE applications SET status = 'DEEMED_APPROVED', "
                    "decided_at = %s, decided_by = 'RTPS-AUTO' "
                    "WHERE id = %s AND status = 'PENDING'", (decided_at, aid))
        audit(conn, aid, "DEEMED_APPROVED", "RTPS-AUTO", "SLA expiry (RTPS Act)")
        approved.append((app_no, mobile))
    conn.commit()
    cur.close()

    if sms:
        for app_no, mobile in approved:
            try:
                sms(mobile, "Sewa Setu: your pension application %s stands approved "
                            "under the RTPS Act." % app_no)
            except Exception:
                pass
    return result


# ---------------------------------------------------------------------------
# OTP + application submission — the single source of truth for both the web
# routes and the Citizen MCP server, so the two interfaces cannot diverge.
# ---------------------------------------------------------------------------
import random as _random  # noqa: E402


def min_age():
    return int(cfg("pension", "min_age", "MIN_AGE", "60"))


def otp_validity_seconds():
    return int(cfg("app", "otp_validity_seconds", "OTP_VALIDITY_SECONDS", "300"))


def otp_max_attempts():
    return int(cfg("app", "otp_max_attempts", "OTP_MAX_ATTEMPTS", "5"))


def otp_send_limit():
    return int(cfg("app", "otp_send_limit", "OTP_SEND_LIMIT", "5"))


def new_application_no():
    return "SSP" + now_ist().strftime("%y") + str(_random.randint(100000, 999999))


class OtpError(Exception):
    def __init__(self, code, user_message):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message


def request_otp(conn, mobile, send=None, now=None):
    """Generate + store an OTP (per-mobile hourly rate limit), optionally sending
    it via `send(mobile, text)`. Returns the code (callers must not leak it)."""
    now = now or now_ist_naive()
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM otps WHERE mobile = %s AND created_at > %s",
                (mobile, now - timedelta(hours=1)))
    if cur.fetchone()[0] >= otp_send_limit():
        cur.close()
        raise OtpError("rate_limited", "Too many OTP requests for this number. "
                       "Please wait a little while before requesting another OTP.")
    code = str(_random.randint(100000, 999999))
    cur.execute("INSERT INTO otps (mobile, code, created_at) VALUES (%s,%s,%s)",
                (mobile, code, now))
    conn.commit()
    cur.close()
    if send:
        send(mobile, "Your Sewa Setu OTP is %s. Valid for 5 minutes." % code)
    return code


def verify_otp(conn, mobile, code, now=None):
    """Validate the latest OTP for a mobile: single-use, attempt-limited, and
    time-limited (IST). Marks it used on success; raises OtpError otherwise."""
    now = now or now_ist_naive()
    cur = conn.cursor()
    cur.execute("SELECT id, code, created_at, used, attempts FROM otps "
                "WHERE mobile = %s ORDER BY id DESC LIMIT 1", (mobile,))
    row = cur.fetchone()
    if not row or row[3]:
        cur.close()
        raise OtpError("invalid", "Invalid OTP. Please request a new OTP.")
    otp_id, otp_code, created_at, _used, attempts = row
    if attempts >= otp_max_attempts():
        cur.close()
        raise OtpError("too_many_attempts",
                       "Too many incorrect attempts. Please request a new OTP.")
    if (now - created_at).total_seconds() > otp_validity_seconds():
        cur.close()
        raise OtpError("expired", "OTP expired. Please request a new OTP.")
    if otp_code == code:
        cur.execute("UPDATE otps SET used = TRUE WHERE id = %s", (otp_id,))
        conn.commit()
        cur.close()
        return True
    cur.execute("UPDATE otps SET attempts = attempts + 1 WHERE id = %s", (otp_id,))
    conn.commit()
    cur.close()
    raise OtpError("mismatch", "Invalid OTP.")


class SubmissionError(Exception):
    """Base for application-submission failures; carries a citizen-facing message
    and a stable `code`, and `where` ('form' | 'index') for the web redirect."""
    code = "error"
    where = "form"

    def __init__(self, user_message, code=None, where=None):
        super().__init__(user_message)
        self.user_message = user_message
        if code:
            self.code = code
        if where:
            self.where = where


def submit_application(conn, *, mobile, applicant_name, dob, village, block,
                       bank_account, ifsc="", marital_status="", gender="",
                       husband_name="", husband_employer="", doc_path="", now=None):
    """Validate and insert one application (the shared core of the web form and
    the Citizen MCP `submit_application` tool). Raises SubmissionError on any
    rejection. Returns {"id", "application_no", "dob"}."""
    now = now or now_ist()
    name = sanitize_name(applicant_name or "")
    village = (village or "").strip()
    block = (block or "").strip()
    bank_account = (bank_account or "").strip()
    ifsc = (ifsc or "").strip().upper()
    dob_raw = dob if not isinstance(dob, str) else dob.strip()

    missing = [label for value, label in [
        (name, "full name"), (dob_raw, "date of birth"), (village, "village/town"),
        (block, "block"), (bank_account, "bank account number")] if not value]
    if missing:
        raise SubmissionError(
            "Please fill in your " + ", ".join(missing) + " before submitting. "
            "You can go back to the earlier steps to add them.", "missing_fields")

    if marital_status == "Widowed" and (not husband_name or not husband_employer):
        raise SubmissionError(
            "For a widowed applicant, please provide the husband's name and his "
            "last employer.", "widow_details")

    if isinstance(dob_raw, str):
        try:
            dob_val = parse_dob(dob_raw)
        except ValueError:
            raise SubmissionError(
                "Please enter your date of birth as DD/MM/YYYY (day first), for "
                "example 05/03/1960 for 5 March 1960.", "dob_format")
    else:
        dob_val = dob_raw

    if not is_eligible(dob_val, now.date(), min_age()):
        raise SubmissionError(
            "To be eligible, the applicant must be at least %d years old on the "
            "date of application." % min_age(), "ineligible")

    if now > scheme_deadline():
        raise SubmissionError("The application deadline has passed.",
                              "deadline", where="index")

    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM applications WHERE mobile = %s "
                "AND status <> 'WITHDRAWN'", (mobile,))
    if cur.fetchone()[0] > 0:
        cur.close()
        raise SubmissionError("An application already exists for this mobile "
                              "number. Duplicate applications are not permitted.",
                              "duplicate", where="index")

    new_id = app_no = None
    for _ in range(5):  # regenerate on the rare application_no collision
        try:
            cur.execute("SAVEPOINT ins")
            cur.execute(
                "INSERT INTO applications (application_no, applicant_name, mobile, "
                "dob, gender, marital_status, husband_name, husband_employer, "
                "village, block, bank_account, ifsc, doc_path, status, submitted_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING',%s) "
                "RETURNING id, application_no",
                (new_application_no(), name, mobile, dob_val, gender, marital_status,
                 husband_name, husband_employer, village, block, bank_account, ifsc,
                 doc_path, now_ist_naive()))
            new_id, app_no = cur.fetchone()
            break
        except psycopg2.IntegrityError as e:
            cur.execute("ROLLBACK TO SAVEPOINT ins")
            if "ux_app_mobile_active" in str(e):
                cur.close(); conn.rollback()
                raise SubmissionError("An application already exists for this "
                                      "mobile number. Duplicate applications are "
                                      "not permitted.", "duplicate", where="index")
            # else application_no collision: loop and regenerate
    if new_id is None:
        cur.close(); conn.rollback()
        raise SubmissionError("We could not submit your application just now. "
                              "Please try again.", "retry")

    cur.execute("SELECT count(*) FROM portal_users WHERE mobile = %s", (mobile,))
    if cur.fetchone()[0] == 0:
        cur.execute("INSERT INTO portal_users (mobile, password_hash) VALUES (%s,%s)",
                    (mobile, hash_password(dob_val.strftime("%d%m%Y"))))
    conn.commit()
    cur.close()
    return {"id": new_id, "application_no": app_no, "dob": dob_val}
