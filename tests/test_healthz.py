"""/healthz is a public liveness probe that reports the running git SHA."""


def test_healthz_ok_and_reports_git_sha(client, appmod, monkeypatch):
    monkeypatch.setenv("GIT_SHA", "deadbeefcafe")
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["git_sha"] == "deadbeefcafe"


def test_healthz_git_sha_defaults_when_unset(client, appmod, monkeypatch):
    monkeypatch.delenv("GIT_SHA", raising=False)
    r = client.get("/healthz")
    assert r.status_code == 200
    assert "git_sha" in r.get_json()
