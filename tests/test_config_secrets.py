"""Security fix: leaked/default credentials and secrets.

Admin login was hardcoded admin/sewasetu@123; the Flask secret_key and DB
password were committed in config/app.ini. Secrets must come from the
environment, the defaults must be gone, and the old default admin login must
stop working.
"""
import os
import pathlib

APPDIR = pathlib.Path(__file__).resolve().parent.parent / "app"


def test_ini_has_no_committed_secrets():
    txt = (APPDIR / "config" / "app.ini").read_text()
    assert "sewasetu@123" not in txt
    assert "ssp-prod-key-2023-donotshare" not in txt
    assert "sewasetu123" not in txt


def test_no_hardcoded_admin_password_in_code():
    assert "sewasetu@123" not in (APPDIR / "app.py").read_text()


def test_old_default_admin_login_rejected(client):
    r = client.post("/admin", data={"username": "admin", "password": "sewasetu@123"})
    assert b"Invalid credentials" in r.data


def test_admin_login_uses_env_credentials(client, appmod):
    r = client.post("/admin",
                    data={"username": appmod.ADMIN_USERNAME,
                          "password": os.environ["ADMIN_PASSWORD"]},
                    follow_redirects=True)
    assert b"Dashboard" in r.data


def test_env_file_example_present():
    assert (pathlib.Path(__file__).resolve().parent.parent / ".env.example").exists()
