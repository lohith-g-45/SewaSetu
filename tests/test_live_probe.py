"""The live-endpoint probe must be crash-proof: one failing probe (a transport
error, a teardown error, an auth refusal) must be recorded as a result, never
abort the whole eval run — otherwise no results.json is written and /evals stays
stale. This reproduces the class of failure seen on the VM, where a probe raised
during client teardown (session-termination 404 behind >1 worker) and the
unhandled ExceptionGroup killed the run.
"""
import os
import sys
import asyncio
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "evals"))
os.environ.setdefault("EVAL_BLACKBOX_DSN", "host=127.0.0.1 dbname=unused")

import run_evals  # noqa: E402


def test_live_probe_never_crashes_and_records_each_check():
    # An unreachable endpoint makes every probe fail at the transport layer
    # (httpx wraps the error in a TaskGroup ExceptionGroup, which is NOT an
    # Exception subclass — so a bare `except Exception` would let it escape).
    results = asyncio.run(run_evals.live_endpoint_checks("http://127.0.0.1:1"))
    assert isinstance(results, list) and len(results) >= 2, "probe produced no results"
    assert all(r["passed"] is False for r in results), "unreachable probe should fail"
    assert all(r.get("why") for r in results), "every result needs an explanation"
    # Each result is a plain dict the dashboard can render.
    for r in results:
        assert {"name", "passed", "why", "latency_ms"} <= set(r)
