# -*- coding: utf-8 -*-
"""Month-end spike load test for Sewa Setu.

Simulates the end-of-month surge: thousands of citizens (and CSC kiosks) hitting
the status portal at once. Each virtual user repeatedly posts a status-login,
which is the request the inherited portal served by opening a brand-new database
connection per request. Under this surge the inherited app exhausts Postgres'
connection limit (the month-end outage); the pooled app caps connections and
stays up.

Run headless, e.g.:
    locust -f load/locustfile.py --headless -u 150 -r 50 -t 30s \
        --host http://127.0.0.1:8100 --only-summary

The same file points at the inherited build and the fixed build; only --host
changes. Sample peak DB connections separately (see load/sample_conns.py).
"""
import random

from locust import HttpUser, task, between


class Citizen(HttpUser):
    wait_time = between(0.0, 0.05)  # a tight month-end surge

    @task(5)
    def check_status(self):
        mobile = "9%09d" % random.randint(0, 999999999)
        with self.client.post("/status",
                              data={"mobile": mobile, "password": "01011960"},
                              catch_response=True, name="POST /status") as r:
            # A working portal answers 2xx/3xx even for a bad login (it just
            # shows "incorrect"). A 5xx or a dropped connection means the DB
            # ran out of connections -> that is the failure we are measuring.
            if r.status_code >= 500:
                r.failure("server error %s" % r.status_code)
            elif 200 <= r.status_code < 400:
                r.success()
            else:
                r.failure("status %s" % r.status_code)

    @task(1)
    def home(self):
        self.client.get("/", name="GET /")
