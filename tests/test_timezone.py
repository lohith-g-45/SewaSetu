"""Fix: naive datetime.now() on a UTC container skewed the deadline and SLA by
5h30m. Time logic is now IST and the window closes at midnight IST."""
import os
from datetime import datetime

import services


def test_deadline_is_midnight_ist_end_of_last_day(monkeypatch):
    monkeypatch.setenv("SCHEME_DEADLINE", "2026-10-31")
    d = services.scheme_deadline()
    # End of 31 Oct IST == 00:00 on 1 Nov IST.
    assert d.year == 2026 and d.month == 11 and d.day == 1
    assert d.hour == 0 and d.minute == 0
    assert d.utcoffset() == services.IST.utcoffset(None)


def test_now_ist_is_offset_from_utc():
    delta = (services.now_ist().replace(tzinfo=None) - datetime.utcnow()).total_seconds()
    assert 5 * 3600 + 1500 < delta < 5 * 3600 + 2100  # ~5h30m ahead of UTC
