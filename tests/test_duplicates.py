"""Reliability fix: duplicate-application race and application_no collisions.

The duplicate check was SELECT-then-INSERT (a race), there was no unique
constraint on mobile or application_no, and application numbers were random
(collisions possible). DB-level uniqueness now backs the rule, a WITHDRAWN
application frees the mobile, and submission handles the conflict gracefully.
"""
import psycopg2
import pytest

from helpers import insert_application, submit_full, find_by_mobile


def test_db_blocks_second_active_application_for_mobile(db):
    insert_application(db, mobile="9000000001", status="PENDING")
    with pytest.raises(psycopg2.IntegrityError):
        insert_application(db, mobile="9000000001", status="PENDING")


def test_withdrawn_frees_the_mobile(db):
    insert_application(db, mobile="9000000001", status="WITHDRAWN")
    # A new active application for the same mobile is allowed.
    insert_application(db, mobile="9000000001", status="PENDING")
    assert find_by_mobile(db, "9000000001")[3] == "PENDING"


def test_application_no_is_unique(db):
    insert_application(db, mobile="9000000001")
    with db.cursor() as cur, pytest.raises(psycopg2.IntegrityError):
        cur.execute("INSERT INTO applications (application_no, mobile, status, submitted_at) "
                    "VALUES ((SELECT application_no FROM applications LIMIT 1), "
                    "'9000000002', 'PENDING', now())")


def test_submission_rejects_duplicate_mobile(client, db):
    insert_application(db, mobile="9000000055", status="PENDING")
    r = submit_full(client, db, mobile="9000000055", dob="01/01/1960")
    assert b"already exists" in r.data.lower() or b"already" in r.data.lower()
    with db.cursor() as cur:
        cur.execute("SELECT count(*) FROM applications WHERE mobile='9000000055'")
        assert cur.fetchone()[0] == 1
