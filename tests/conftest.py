"""Pytest harness for Sewa Setu.

Runs against a DISPOSABLE Postgres (never the production/seed database). The
test database is created fresh per session from app/schema.sql and truncated
before every test, so tests are deterministic and isolated.

Point the harness at any Postgres with:
    SEWASETU_TEST_DSN="host=127.0.0.1 port=55432 user=test password=test"
The default matches the throwaway container used in development:
    docker run -d --name sewasetu-testdb -e POSTGRES_PASSWORD=test \
        -e POSTGRES_USER=test -e POSTGRES_DB=postgres \
        -p 127.0.0.1:55432:5432 postgres:15
"""
import os
import sys
import shutil
import tempfile
import pathlib

import psycopg2
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
sys.path.insert(0, str(APP_DIR))

_BASE = os.environ.get("SEWASETU_TEST_DSN",
                       "host=127.0.0.1 port=55432 user=test password=test")
TEST_DB = "sewasetu_test"


def _dsn(dbname):
    return _BASE + " dbname=" + dbname


@pytest.fixture(scope="session", autouse=True)
def _create_test_db():
    admin = psycopg2.connect(_dsn("postgres"))
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()", (TEST_DB,))
        cur.execute("DROP DATABASE IF EXISTS " + TEST_DB)
        cur.execute("CREATE DATABASE " + TEST_DB)
    admin.close()
    conn = psycopg2.connect(_dsn(TEST_DB))
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute((APP_DIR / "schema.sql").read_text())
        for mig in sorted((APP_DIR / "migrations").glob("*.sql")):
            cur.execute(mig.read_text())
    conn.close()
    # Expose the DSN and non-DB config so the app under test is fully env-driven.
    os.environ["DATABASE_URL"] = _dsn(TEST_DB)
    os.environ["SECRET_KEY"] = "test-secret-key"
    os.environ["ADMIN_USERNAME"] = "admin"
    os.environ["ADMIN_PASSWORD"] = "test-admin-pass"
    os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="sewasetu-test-uploads-")
    yield
    shutil.rmtree(os.environ["UPLOAD_DIR"], ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean():
    conn = psycopg2.connect(_dsn(TEST_DB))
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("TRUNCATE applications, portal_users, otps, audit_log RESTART IDENTITY")
    conn.close()
    # Clear any acknowledgment files so a reset id never serves a stale PDF.
    ack = os.path.join(os.environ.get("UPLOAD_DIR", ""), "ack")
    shutil.rmtree(ack, ignore_errors=True)
    yield


@pytest.fixture
def db():
    conn = psycopg2.connect(_dsn(TEST_DB))
    conn.autocommit = True
    yield conn
    conn.close()


@pytest.fixture
def appmod(monkeypatch):
    """The imported Flask app module, wired to the test DB with SMS captured."""
    import app as appmod

    def _get_db():
        return psycopg2.connect(_dsn(TEST_DB))

    monkeypatch.setattr(appmod, "get_db", _get_db)
    # In tests the pool is bypassed; returning a connection just closes it.
    monkeypatch.setattr(appmod, "put_db", lambda conn: conn and conn.close(), raising=False)
    sent = []
    monkeypatch.setattr(appmod, "send_sms", lambda mobile, text: sent.append((mobile, text)))
    appmod.app.config["TESTING"] = True
    appmod.app.config["WTF_CSRF_ENABLED"] = False
    appmod.sent_sms = sent
    return appmod


@pytest.fixture
def client(appmod):
    return appmod.app.test_client()
