"""The public, read-only /evals dashboard renders the latest results file."""
import json


def test_evals_dashboard_renders_results(client, appmod, monkeypatch, tmp_path):
    results = {
        "generated_at": "2026-10-09T19:00:00+00:00",
        "git_sha": "abcdef1234567890",
        "total": 2, "passed": 2, "failed": 0,
        "cases": [
            {"name": "Deemed approval back-dated", "category": "Top-5 #1",
             "passed": True, "error": None,
             "trace": {"input": {"x": 1}, "expected": {"y": 2}, "actual": {"y": 2}},
             "duration_ms": 3.1},
        ],
    }
    f = tmp_path / "results.json"
    f.write_text(json.dumps(results))
    monkeypatch.setattr(appmod, "EVALS_PATH", str(f))
    r = client.get("/evals")
    assert r.status_code == 200
    assert b"2/2 passed" in r.data
    assert b"abcdef123456" in r.data           # git sha shown
    assert "Deemed approval back-dated".encode() in r.data


def test_evals_dashboard_handles_missing_file(client, appmod, monkeypatch):
    monkeypatch.setattr(appmod, "EVALS_PATH", "/nonexistent/results.json")
    r = client.get("/evals")
    assert r.status_code == 200
    assert b"No evaluation results" in r.data
