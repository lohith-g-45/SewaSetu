"""Sanity checks that the test harness itself works."""


def test_homepage_up(client):
    assert client.get("/").status_code == 200


def test_clean_db_is_empty(db):
    with db.cursor() as cur:
        cur.execute("SELECT count(*) FROM applications")
        assert cur.fetchone()[0] == 0
