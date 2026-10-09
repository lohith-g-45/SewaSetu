"""Finding 4 (top-5 #4): month-end DB connection exhaustion.

A new psycopg2 connection was opened per request and held while the slow
acknowledgment PDF (a 2,000-iteration draw loop) was generated, so month-end
spikes exhausted Postgres ("too many clients already" -> 500/504). The fix:
pooled connections, and release the connection BEFORE the slow PDF work, with a
pure renderer that needs no DB.
"""
from app import render_acknowledgment
from helpers import insert_application


def test_render_acknowledgment_is_pure():
    pdf = render_acknowledgment({
        "application_no": "SSP1", "applicant_name": "প্ৰণৱ কুমাৰ",
        "mobile": "9000000001", "dob": "1960-01-01", "village": "Kakotibari",
        "block": "Sonari", "bank_account": "1234567890", "ifsc": "SBIN0001",
        "submitted_at": "2026-01-01 10:00:00", "status": "PENDING"})
    assert pdf[:4] == b"%PDF"


def test_ack_releases_db_before_rendering(client, appmod, db, monkeypatch):
    aid = insert_application(db, mobile="9000000001")
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["portal_mobile"] = "9000000001"

    live = {"n": 0, "at_render": None}
    real_get, real_put = appmod.get_db, appmod.put_db
    monkeypatch.setattr(appmod, "get_db",
                        lambda: (live.__setitem__("n", live["n"] + 1) or real_get()))
    monkeypatch.setattr(appmod, "put_db",
                        lambda c: (live.__setitem__("n", live["n"] - 1) or real_put(c)))
    orig = appmod.render_acknowledgment
    monkeypatch.setattr(appmod, "render_acknowledgment",
                        lambda f: (live.__setitem__("at_render", live["n"]) or orig(f)))

    r = client.get("/ack/%d.pdf" % aid)
    assert r.status_code == 200
    # The PDF must be rendered with NO database connection checked out.
    assert live["at_render"] == 0


def test_get_db_waits_for_a_free_pooled_connection(monkeypatch):
    """Under a surge the pool must act as a bounded queue: wait briefly for a
    connection instead of erroring immediately."""
    import services
    from psycopg2.pool import PoolError

    class FakePool:
        def __init__(self):
            self.calls = 0

        def getconn(self):
            self.calls += 1
            if self.calls < 3:
                raise PoolError("connection pool exhausted")
            return "conn-ok"

    fp = FakePool()
    monkeypatch.setattr(services, "_ensure_pool", lambda: fp)
    assert services.get_db(timeout=1.0, interval=0.01) == "conn-ok"
    assert fp.calls == 3


def test_get_db_gives_up_after_timeout(monkeypatch):
    import pytest
    import services
    from psycopg2.pool import PoolError

    class AlwaysBusy:
        def getconn(self):
            raise PoolError("connection pool exhausted")

    monkeypatch.setattr(services, "_ensure_pool", lambda: AlwaysBusy())
    with pytest.raises(PoolError):
        services.get_db(timeout=0.2, interval=0.02)


def test_put_db_tolerates_pool_bookkeeping_error(monkeypatch):
    """A pool bookkeeping hiccup under churn must never become a citizen 500:
    put_db swallows it and closes the connection instead of raising."""
    import services
    from psycopg2.pool import PoolError

    closed = {"v": False}

    class Conn:
        def close(self):
            closed["v"] = True

    class Pool:
        def putconn(self, conn):
            raise PoolError("trying to put unkeyed connection")

    monkeypatch.setattr(services, "_POOL", Pool())
    services.put_db(Conn())  # must not raise
    assert closed["v"] is True
