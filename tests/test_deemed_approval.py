"""Finding 1 (top-5 #1): deemed approval is dead.

Under the RTPS Act a PENDING application older than the 15-day SLA stands
approved. The nightly job crashed on a missing config file, so ~4,520 overdue
applications are stuck. These tests pin the correct behaviour of the fixed job.
"""
from datetime import datetime, timedelta

from services import run_deemed_approval, IST
from helpers import insert_application, row


def _dt(y, m, d, hh=10, mm=0):
    return datetime(y, m, d, hh, mm)


def now_ist_fixed():
    # A deterministic "now" in IST for the tests.
    return datetime(2026, 2, 1, 2, 0, tzinfo=IST)


def test_overdue_pending_becomes_deemed_approved(db):
    app_id = insert_application(db, submitted_at=_dt(2026, 1, 1))  # 31 days before "now"
    run_deemed_approval(db, now=now_ist_fixed())
    status, decided_at, decided_by, _, _ = row(db, app_id)
    assert status == "DEEMED_APPROVED"
    assert decided_by == "RTPS-AUTO"


def test_decided_at_is_sla_expiry_not_run_time(db):
    # Job runs late (catch-up); decided_at must be when approval legally occurred:
    # submitted_at + 15 days, NOT the time the job happened to run.
    app_id = insert_application(db, submitted_at=_dt(2026, 1, 1))
    run_deemed_approval(db, now=now_ist_fixed())
    _, decided_at, _, _, _ = row(db, app_id)
    assert decided_at == _dt(2026, 1, 16)  # 2026-01-01 + 15 days


def test_within_sla_untouched(db):
    app_id = insert_application(db, submitted_at=_dt(2026, 1, 28))  # 4 days before now
    run_deemed_approval(db, now=now_ist_fixed())
    status, _, _, _, _ = row(db, app_id)
    assert status == "PENDING"


def test_non_pending_untouched(db):
    app_id = insert_application(db, status="REJECTED", submitted_at=_dt(2026, 1, 1),
                               decided_at=_dt(2026, 1, 5), decided_by="admin")
    run_deemed_approval(db, now=now_ist_fixed())
    status, decided_at, decided_by, _, _ = row(db, app_id)
    assert status == "REJECTED" and decided_by == "admin"


def test_idempotent(db):
    app_id = insert_application(db, submitted_at=_dt(2026, 1, 1))
    r1 = run_deemed_approval(db, now=now_ist_fixed())
    _, decided_at_1, _, _, _ = row(db, app_id)
    r2 = run_deemed_approval(db, now=now_ist_fixed())
    _, decided_at_2, _, _, _ = row(db, app_id)
    assert r1["count"] == 1 and r2["count"] == 0
    assert decided_at_1 == decided_at_2


def test_dry_run_changes_nothing(db):
    app_id = insert_application(db, submitted_at=_dt(2026, 1, 1))
    res = run_deemed_approval(db, now=now_ist_fixed(), dry_run=True)
    status, _, _, _, _ = row(db, app_id)
    assert status == "PENDING"
    assert res["count"] == 1  # reports what it *would* approve


def test_under_60_overdue_is_not_approved_but_flagged(db):
    # Overdue but ineligible (under 60 on the application date): must NOT be
    # deemed-approved; it is reported as flagged for the DC instead.
    app_id = insert_application(db, submitted_at=_dt(2026, 1, 1), dob="1975-01-01")
    res = run_deemed_approval(db, now=now_ist_fixed())
    status, _, _, _, _ = row(db, app_id)
    assert status == "PENDING"
    assert app_id in [f["id"] for f in res.get("flagged_ineligible", [])]


def test_sends_one_sms_per_approval(db):
    insert_application(db, mobile="9111111111", submitted_at=_dt(2026, 1, 1))
    insert_application(db, mobile="9222222222", submitted_at=_dt(2026, 1, 2))
    sent = []
    run_deemed_approval(db, now=now_ist_fixed(), sms=lambda to, text: sent.append(to))
    assert sorted(sent) == ["9111111111", "9222222222"]
