# -*- coding: utf-8 -*-
"""Nightly (and startup catch-up) RTPS deemed-approval job.

Under the Purvanchal Right to Public Services Act, an application not processed
within the statutory SLA stands approved. This marks such applications
DEEMED_APPROVED, back-dating decided_at to the SLA expiry, and notifies the
applicant by SMS.

Fixed: previously read config/settings.ini, which was removed when config was
consolidated into config/app.ini (CR-2026-031); the job had been crashing with
FileNotFoundError since. Now uses the shared service layer and config/app.ini,
is idempotent, timezone-correct (IST), and safe to run on every startup.

Scheduled via cron at 02:00 (see deploy/crontab) and once at container start.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from services import run_deemed_approval, get_conn, now_ist, cfg


def _send_sms(mobile, text):
    url = cfg("app", "sms_gateway_url", "SMS_GATEWAY_URL", "http://smsgw:8025")
    requests.post(url + "/api/send", json={"to": mobile, "text": text}, timeout=5)


def main():
    dry_run = "--dry-run" in sys.argv
    conn = get_conn()
    try:
        res = run_deemed_approval(conn, dry_run=dry_run, sms=None if dry_run else _send_sms)
    finally:
        conn.close()
    print("%s deemed approval%s: %d application(s)"
          % (now_ist().strftime("%Y-%m-%d %H:%M:%S"),
             " (dry-run)" if dry_run else "", res["count"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
