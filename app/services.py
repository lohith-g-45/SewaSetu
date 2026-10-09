# -*- coding: utf-8 -*-
"""Sewa Setu service layer.

Business logic shared by the web routes and (later) the MCP servers, so
validation, authorization, Unicode handling and the RTPS deemed-approval rule
exist in exactly one place. Dependency-light on purpose: no Flask import, so a
cron job or an MCP server can use it directly.
"""
import os
import re
import unicodedata
import configparser
from datetime import datetime, timedelta, timezone

import psycopg2

# Longest applicant name we store; fits the applications.applicant_name
# VARCHAR(100) column. Counted in characters, not bytes.
NAME_MAXLEN = 100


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


def get_conn():
    """Connect to Postgres. DATABASE_URL (libpq DSN) wins, else per-field config."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return psycopg2.connect(url)
    return psycopg2.connect(
        host=cfg("database", "host", "DB_HOST", "db"),
        port=cfg("database", "port", "DB_PORT", "5432"),
        dbname=cfg("database", "name", "DB_NAME", "sewasetu"),
        user=cfg("database", "user", "DB_USER", "sewasetu"),
        password=cfg("database", "password", "DB_PASSWORD", ""),
    )


def sla_days():
    return int(cfg("pension", "sla_days", "SLA_DAYS", "15"))


# ---------------------------------------------------------------------------
# RTPS deemed approval (top-5 #1)
# ---------------------------------------------------------------------------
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

    cur = conn.cursor()
    cur.execute("SELECT id, application_no, mobile, submitted_at FROM applications "
                "WHERE status = 'PENDING' AND submitted_at < %s ORDER BY id", (cutoff,))
    rows = cur.fetchall()
    result = {"count": len(rows), "ids": [r[0] for r in rows],
              "applications": [{"id": r[0], "application_no": r[1], "mobile": r[2]}
                               for r in rows]}
    if dry_run or not rows:
        cur.close()
        return result

    approved = []
    for aid, app_no, mobile, submitted_at in rows:
        decided_at = submitted_at + timedelta(days=sla)
        cur.execute("UPDATE applications SET status = 'DEEMED_APPROVED', "
                    "decided_at = %s, decided_by = 'RTPS-AUTO' "
                    "WHERE id = %s AND status = 'PENDING'", (decided_at, aid))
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
