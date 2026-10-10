"""The public, read-only /evals dashboard renders the latest results file."""
import json


def test_evals_dashboard_renders_results(client, appmod, monkeypatch, tmp_path):
    results = {
        "generated_at": "2026-10-09T19:00:00+00:00",
        "git_sha": "abcdef1234567890",
        "base_url": "https://34.100.253.46.sslip.io",
        "agent_target": "http://127.0.0.1:8097",
        "agent_mode": "scripted (no LLM key)",
        "total": 3, "passed": 3, "failed": 0,
        "live_endpoint": [
            {"name": "citizen endpoint: MCP initialize over https://34.100.253.46.sslip.io/mcp/citizen/",
             "passed": True, "why": "initialize succeeded (Host accepted, no 421)",
             "latency_ms": 120.0},
        ],
        "agent_scenarios": [
            {"name": "Elderly citizen applies with an Assamese name",
             "category": "Apply (MCP)", "passed": True,
             "why": "name stored intact, PENDING", "latency_ms": 410.0,
             "transcript": "evals/transcripts/elderly.md",
             "trace": [{"tool": "submit_application", "args": {"mobile": "900"},
                        "is_error": False, "result": {"status": "PENDING"},
                        "error": None, "latency_ms": 320.0}]},
        ],
        "unit_checks": [
            {"name": "DOB parsed day-first", "passed": True, "error": None,
             "duration_ms": 1.2},
        ],
    }
    f = tmp_path / "results.json"
    f.write_text(json.dumps(results))
    monkeypatch.setattr(appmod, "EVALS_PATH", str(f))
    r = client.get("/evals")
    assert r.status_code == 200
    assert b"3/3 passed" in r.data
    assert b"abcdef123456" in r.data           # git sha shown
    assert b"Live endpoint" in r.data          # live probe section rendered
    assert b"Agent scenarios" in r.data and b"Unit checks" in r.data
    assert "Elderly citizen applies with an Assamese name".encode() in r.data
    assert b"DOB parsed day-first" in r.data
    assert b"submit_application" in r.data      # tool-call trace rendered


def test_evals_dashboard_handles_missing_file(client, appmod, monkeypatch):
    monkeypatch.setattr(appmod, "EVALS_PATH", "/nonexistent/results.json")
    r = client.get("/evals")
    assert r.status_code == 200
    assert b"No evaluation results" in r.data
