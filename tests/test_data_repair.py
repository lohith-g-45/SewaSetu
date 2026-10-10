"""Data-repair migrations: deemed-approval backlog and name repair/flagging.
Repairs are idempotent and never invent data."""
from services import repair_names, run_deemed_approval, IST
from helpers import insert_application, row


def _name(db, aid):
    with db.cursor() as cur:
        cur.execute("SELECT applicant_name, name_review, name_review_reason "
                    "FROM applications WHERE id=%s", (aid,))
        return cur.fetchone()


def test_mojibake_repaired_exactly_and_flagged(db):
    # 'পদ্মেশ' double-encoded (utf-8 bytes read as latin-1, re-encoded utf-8).
    moji = "পদ্মেশ".encode("utf-8").decode("latin-1")
    aid = insert_application(db, mobile="9000000001", name=moji)
    res = repair_names(db)
    name, review, reason = _name(db, aid)
    assert name == "পদ্মেশ"
    assert review is True and reason == "mojibake-truncated"
    assert res["mojibake_repaired"] >= 1


def test_latin_20_flagged_not_changed(db):
    aid = insert_application(db, mobile="9000000002", name="Padmeswari Choudhury")  # 20
    repair_names(db)
    name, review, reason = _name(db, aid)
    assert name == "Padmeswari Choudhury"  # unchanged, not invented
    assert review is True and reason == "latin-truncated-20"


def test_repair_is_idempotent(db):
    moji = "পদ্মেশ".encode("utf-8").decode("latin-1")
    insert_application(db, mobile="9000000003", name=moji)
    r1 = repair_names(db)
    r2 = repair_names(db)
    assert r1["mojibake_repaired"] == 1
    assert r2["mojibake_repaired"] == 0  # already repaired


def test_backlog_dry_run_reports_without_writing(db):
    from datetime import datetime
    insert_application(db, submitted_at=datetime(2026, 1, 1), dob="1960-01-01")
    res = run_deemed_approval(db, now=datetime(2026, 3, 1, tzinfo=IST), dry_run=True)
    assert res["count"] == 1
    assert row(db, 1)[0] == "PENDING"  # nothing written


def test_deploy_repair_is_idempotent_on_rerun(db):
    """The deploy repair (names + backlog) must be safe to run on every startup:
    the second run changes nothing."""
    from datetime import datetime
    moji = "পদ্মেশ".encode("utf-8").decode("latin-1")
    insert_application(db, mobile="9000000101", name=moji)                 # mojibake
    insert_application(db, mobile="9000000102", name="Padmeswari Choudhury")  # truncated-20
    insert_application(db, mobile="9000000103", name="Eligible Overdue",
                       dob="1950-01-01", submitted_at=datetime(2026, 1, 1))  # overdue+eligible

    # First run applies repairs.
    n1 = repair_names(db)
    b1 = run_deemed_approval(db)
    assert n1["mojibake_repaired"] == 1 and n1["flagged_total"] >= 2
    assert b1["count"] >= 1

    def snapshot():
        with db.cursor() as cur:
            cur.execute("SELECT id, applicant_name, name_review, name_review_reason, "
                        "status, decided_at, decided_by FROM applications ORDER BY id")
            apps = cur.fetchall()
            cur.execute("SELECT count(*) FROM audit_log")
            audit = cur.fetchone()[0]
        return apps, audit

    before = snapshot()

    # Second run must be a no-op.
    n2 = repair_names(db)
    b2 = run_deemed_approval(db)
    assert n2["mojibake_repaired"] == 0 and n2["flagged_total"] == 0
    assert b2["count"] == 0

    assert snapshot() == before, "second repair run changed data or wrote audit rows"
