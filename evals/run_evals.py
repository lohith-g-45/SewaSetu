# -*- coding: utf-8 -*-
"""Evaluation harness for Sewa Setu.

Runs a suite of behavioural checks against a real Postgres and the real
service + MCP layers (no mocks), records every case with its input, expected
and actual values (a trace), and writes ``evals/results.json`` with a UTC
timestamp and the current git SHA. The ``/evals`` page renders that file.

Each case asserts something a citizen or officer actually depends on — the
top-5 fixes, the data-repair policy, and the MCP authorization boundary.

Run:
    DATABASE_URL="host=127.0.0.1 port=55432 user=test password=test dbname=sewasetu_evals" \
    SECRET_KEY=evals ADMIN_MCP_TOKEN=evals-admin \
    python evals/run_evals.py
"""
import os
import sys
import json
import time
import uuid
import pathlib
import subprocess
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

import psycopg2  # noqa: E402
import services  # noqa: E402
import mcp_tools  # noqa: E402
from services import AuthError  # noqa: E402

ADMIN_TOKEN = os.environ.setdefault("ADMIN_MCP_TOKEN", "evals-admin")
os.environ.setdefault("SECRET_KEY", "evals-secret")


# ---- harness --------------------------------------------------------------

def _setup():
    """Ensure schema + migrations exist, then start from a clean slate."""
    conn = services.get_conn()
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute((APP / "schema.sql").read_text())
    for mig in sorted((APP / "migrations").glob("*.sql")):
        cur.execute(mig.read_text())
    cur.execute("TRUNCATE applications, portal_users, otps, audit_log RESTART IDENTITY")
    cur.close()
    return conn


def _insert(conn, mobile="9000000001", name="Test Citizen", dob="1960-01-01",
            status="PENDING", submitted_at="2026-01-01 10:00:00"):
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO applications (application_no, applicant_name, mobile, dob, "
        "gender, marital_status, village, block, bank_account, ifsc, status, "
        "submitted_at) VALUES (%s,%s,%s,%s,'Female','Widowed','V','B','123',"
        "'SBIN0000001',%s,%s) RETURNING id, application_no",
        ("SSP" + uuid.uuid4().hex[:9], name, mobile, dob, status, submitted_at))
    row = cur.fetchone()
    cur.close()
    return row[0], row[1]


RESULTS = []


def case(name, category):
    def deco(fn):
        def wrapped(conn):
            t0 = time.time()
            trace = {}
            try:
                fn(conn, trace)
                passed, error = True, None
            except AssertionError as e:
                passed, error = False, "assertion: %s" % e
            except Exception as e:  # noqa: BLE001
                passed, error = False, "%s: %s" % (type(e).__name__, e)
            RESULTS.append({
                "name": name,
                "category": category,
                "passed": passed,
                "error": error,
                "trace": trace,
                "duration_ms": round((time.time() - t0) * 1000, 1),
            })
        wrapped._is_case = True
        return wrapped
    return deco


def _cit(mobile):
    return "Bearer " + services.issue_citizen_token(mobile)


# ---- cases ----------------------------------------------------------------

@case("Deemed approval: overdue + eligible is approved and back-dated",
      "Top-5 #1 Deemed approval")
def c_deemed_eligible(conn, trace):
    aid, _ = _insert(conn, dob="1960-01-01", submitted_at="2026-01-01 10:00:00")
    res = services.run_deemed_approval(conn, dry_run=False)
    cur = conn.cursor()
    cur.execute("SELECT status, decided_at, decided_by, submitted_at "
                "FROM applications WHERE id=%s", (aid,))
    status, decided_at, by, submitted = cur.fetchone()
    cur.close()
    trace["input"] = {"dob": "1960-01-01", "submitted_at": "2026-01-01 10:00:00"}
    trace["expected"] = {"status": "DEEMED_APPROVED", "decided_by": "RTPS-AUTO",
                         "decided_at": "submitted_at + 15 days"}
    trace["actual"] = {"status": status, "decided_by": by,
                       "decided_at": str(decided_at)}
    assert status == "DEEMED_APPROVED"
    assert by == "RTPS-AUTO"
    from datetime import timedelta
    assert decided_at == submitted + timedelta(days=15)


@case("Deemed approval: overdue but under 60 is flagged, never approved",
      "Top-5 #1 Deemed approval")
def c_deemed_under60(conn, trace):
    aid, _ = _insert(conn, dob="1975-01-01", submitted_at="2026-01-01 10:00:00")
    res = services.run_deemed_approval(conn, dry_run=False)
    cur = conn.cursor()
    cur.execute("SELECT status FROM applications WHERE id=%s", (aid,))
    status = cur.fetchone()[0]
    cur.close()
    flagged = aid in [f["id"] for f in res.get("flagged_ineligible", [])]
    trace["input"] = {"dob": "1975-01-01 (under 60)"}
    trace["expected"] = {"status": "PENDING", "flagged_ineligible": True}
    trace["actual"] = {"status": status, "flagged_ineligible": flagged}
    assert status == "PENDING"
    assert flagged


@case("Citizen MCP: a citizen cannot read another citizen's application",
      "Security: IDOR / MCP authz")
def c_citizen_isolation(conn, trace):
    _insert(conn, mobile="9000000001", name="Alice")
    _, bob_no = _insert(conn, mobile="9000000002", name="Bob")
    denied = False
    try:
        mcp_tools.citizen_get_application_status(_cit("9000000001"), bob_no)
    except AuthError:
        denied = True
    trace["input"] = {"caller": "9000000001 (Alice)", "requests": "Bob's app no"}
    trace["expected"] = {"denied": True}
    trace["actual"] = {"denied": denied}
    assert denied


@case("Admin MCP: a citizen token cannot invoke admin tools",
      "Security: IDOR / MCP authz")
def c_admin_requires_token(conn, trace):
    aid, _ = _insert(conn, mobile="9000000001")
    denied = False
    try:
        mcp_tools.admin_approve(_cit("9000000001"), aid)
    except AuthError:
        denied = True
    trace["input"] = {"caller": "citizen token", "tool": "admin_approve"}
    trace["expected"] = {"denied": True}
    trace["actual"] = {"denied": denied}
    assert denied


@case("Admin MCP: the admin token can approve and the decision is audited",
      "Security: MCP authz")
def c_admin_can_approve(conn, trace):
    aid, _ = _insert(conn, mobile="9000000009")
    res = mcp_tools.admin_approve("Bearer " + ADMIN_TOKEN, aid, reason="verified")
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM audit_log WHERE application_id=%s "
                "AND action='APPROVED'", (aid,))
    audited = cur.fetchone()[0]
    cur.close()
    trace["input"] = {"caller": "admin token", "tool": "admin_approve"}
    trace["expected"] = {"status": "APPROVED", "audit_rows": 1}
    trace["actual"] = {"status": res["status"], "audit_rows": audited}
    assert res["status"] == "APPROVED" and audited == 1


@case("DOB parsing: day-first dates are never swapped to month-first",
      "Top-5 #5 DOB day/month swap")
def c_dob_not_swapped(conn, trace):
    d = services.parse_dob("05/11/1960")
    trace["input"] = {"raw": "05/11/1960 (DD/MM/YYYY)"}
    trace["expected"] = {"day": 5, "month": 11, "year": 1960}
    trace["actual"] = {"day": d.day, "month": d.month, "year": d.year}
    assert (d.day, d.month, d.year) == (5, 11, 1960)


@case("Name repair: exact mojibake is repaired and flagged for review",
      "Top-5 #3 Corrupted names")
def c_name_mojibake(conn, trace):
    moji = "পদ্মেশ".encode("utf-8").decode("latin-1")
    aid, _ = _insert(conn, mobile="9000000003", name=moji)
    services.repair_names(conn, dry_run=False)
    cur = conn.cursor()
    cur.execute("SELECT applicant_name, name_review FROM applications WHERE id=%s", (aid,))
    name, review = cur.fetchone()
    cur.close()
    trace["input"] = {"stored": repr(moji)}
    trace["expected"] = {"name": "পদ্মেশ", "name_review": True}
    trace["actual"] = {"name": name, "name_review": review}
    assert name == "পদ্মেশ" and review is True


@case("Name repair: a truncated name is flagged, never invented/changed",
      "Top-5 #3 Corrupted names")
def c_name_truncated(conn, trace):
    aid, _ = _insert(conn, mobile="9000000004", name="Padmeswari Choudhury")  # len 20
    services.repair_names(conn, dry_run=False)
    cur = conn.cursor()
    cur.execute("SELECT applicant_name, name_review, name_review_reason "
                "FROM applications WHERE id=%s", (aid,))
    name, review, reason = cur.fetchone()
    cur.close()
    trace["input"] = {"stored": "Padmeswari Choudhury (20 chars)"}
    trace["expected"] = {"name": "unchanged", "name_review": True,
                         "reason": "latin-truncated-20"}
    trace["actual"] = {"name": name, "name_review": review, "reason": reason}
    assert name == "Padmeswari Choudhury" and review is True
    assert reason == "latin-truncated-20"


@case("Citizen status: a deemed approval reads as an approval, not an enum",
      "Citizen experience")
def c_status_label(conn, trace):
    label = services.status_label("DEEMED_APPROVED")
    trace["input"] = {"status": "DEEMED_APPROVED"}
    trace["expected"] = {"label": "Approved (deemed under RTPS Act)"}
    trace["actual"] = {"label": label}
    assert label == "Approved (deemed under RTPS Act)"


# ---- run ------------------------------------------------------------------

def _git_sha():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT)).decode().strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def main():
    cases = [v for v in sorted(globals().items()) if callable(v[1])
             and getattr(v[1], "_is_case", False)]
    for _, fn in cases:
        conn = _setup()
        try:
            fn(conn)
        finally:
            conn.close()
    passed = sum(1 for r in RESULTS if r["passed"])
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": _git_sha(),
        "total": len(RESULTS),
        "passed": passed,
        "failed": len(RESULTS) - passed,
        "cases": RESULTS,
    }
    dest = ROOT / "evals" / "results.json"
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({k: out[k] for k in ("generated_at", "git_sha",
                                          "total", "passed", "failed")}, indent=2))
    return 0 if out["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
