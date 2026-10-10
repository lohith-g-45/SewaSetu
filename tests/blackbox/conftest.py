"""Black-box harness that runs the SAME tests against two code bases:

  - the untouched inherited app (git worktree at commit de92004), and
  - the current fixed app (this repo's app/),

using only HTTP routes (Flask test client) and DB state that exist in BOTH.
The point: each regression test must FAIL on the inherited code (proving the bug
is real) and PASS on the fixed code — unlike the unit tests, which fail on the
inherited code only with ImportError because the new functions don't exist yet.

Selected by two environment variables (set by scripts/verify_against_inherited.sh):
  SEWASETU_APP_DIR        path to the app/ under test
  SEWASETU_BLACKBOX_DSN   libpq DSN (incl. dbname) the app AND these fixtures share
"""
import os
import sys
import glob
import tempfile

import psycopg2
import pytest

APP_DIR = os.environ.get("SEWASETU_APP_DIR")
DSN = os.environ.get("SEWASETU_BLACKBOX_DSN")

# The black-box suite only runs under scripts/verify_against_inherited.sh, which
# sets these. In the normal `pytest` run they are unset, so skip collection
# entirely (otherwise the fixtures/tests would error on the missing target).
if not (APP_DIR and DSN):
    collect_ignore_glob = ["*"]
else:
    sys.path.insert(0, APP_DIR)


def _tables(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        return [r[0] for r in cur.fetchall()]


@pytest.fixture(scope="session", autouse=True)
def _schema():
    # Reset the public schema and load the app-under-test's OWN schema (plus its
    # migrations, if it has any). The inherited app gets only its schema.sql.
    conn = psycopg2.connect(DSN)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        cur.execute(open(os.path.join(APP_DIR, "schema.sql")).read())
        for mig in sorted(glob.glob(os.path.join(APP_DIR, "migrations", "*.sql"))):
            cur.execute(open(mig).read())
    conn.close()
    yield


@pytest.fixture(autouse=True)
def _clean():
    conn = psycopg2.connect(DSN)
    conn.autocommit = True
    tbls = _tables(conn)
    if tbls:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE %s RESTART IDENTITY" % ", ".join(tbls))
    conn.close()
    yield


@pytest.fixture
def db():
    conn = psycopg2.connect(DSN)
    conn.autocommit = True
    yield conn
    conn.close()


@pytest.fixture
def appmod(monkeypatch):
    import app as appmod
    # Capture SMS so no real gateway call is attempted (both apps have send_sms).
    sent = []
    monkeypatch.setattr(appmod, "send_sms", lambda mobile, text: sent.append((mobile, text)))
    appmod.app.config["TESTING"] = True
    appmod.sent_sms = sent
    return appmod


@pytest.fixture
def client(appmod):
    return appmod.app.test_client()
