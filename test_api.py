import os
import runpy
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

import api
import dashboard
import healthtrack
from test_healthtrack import setUpModule  # noqa: F401 (unittest runs it)

PASSWORD = "secret-pass"


def local_noon(days_ago=0):
    return datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.real_db_path = api.DB_PATH
        api.DB_PATH = os.path.join(self.tmp.name, "test.db")
        api.login_attempts.clear()
        self.client = TestClient(api.app)

    def tearDown(self):
        api.DB_PATH = self.real_db_path
        self.tmp.cleanup()

    def register(self, patient_id="P-1001"):
        r = self.client.post("/api/register", json={"patient_id": patient_id, "password": PASSWORD})
        self.assertEqual(r.status_code, 201, r.text)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def add_log(self, patient_id, description, severity, logged_at):
        with closing(healthtrack.connect(api.DB_PATH)) as conn:
            healthtrack.add_log(conn, patient_id, description, severity, logged_at)

    def assertError(self, response, status, message):
        self.assertEqual(response.status_code, status, response.text)
        self.assertIn(message, response.json()["error"] + str(response.json().get("details", "")))

    def test_1_register(self):
        auth = self.register("P-1001")
        self.assertEqual(self.client.get("/api/me", headers=auth).json()["patient_id"], "P-1001")
        self.assertError(self.client.post("/api/register", json={"patient_id": "p-1001", "password": PASSWORD}),
                         409, "already registered")
        self.assertError(self.client.post("/api/register", json={"patient_id": "P-2", "password": "short"}),
                         400, "at least 8 characters")

    def test_2_login(self):
        self.register("P-1001")
        r = self.client.post("/api/login", json={"patient_id": "p-1001", "password": PASSWORD})
        self.assertEqual(r.json()["patient_id"], "P-1001")
        self.assertError(self.client.post("/api/login", json={"patient_id": "P-1001", "password": "wrong-pass"}),
                         401, "Wrong patient ID or password.")

    def test_3_logout(self):
        auth = self.register()
        self.assertEqual(self.client.post("/api/logout", headers=auth).json(), {"message": "Logged out."})
        self.assertError(self.client.get("/api/me", headers=auth), 401, "Not logged in")

    def test_4_me(self):
        auth = self.register("P-1001")
        self.assertEqual(self.client.get("/api/me", headers=auth).json(), {"patient_id": "P-1001", "share_token": None})
        self.assertError(self.client.get("/api/me"), 401, "Not logged in")
        self.assertEqual(self.client.head("/api/me", headers=auth).status_code, 200)

    def test_5_add_symptom_validates_input(self):
        auth = self.register()
        r = self.client.post("/api/symptoms", json={"description": "Headache", "severity": 5}, headers=auth)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["message"], "Symptom entry saved.")
        self.assertEqual((r.json()["entry"]["description"], r.json()["entry"]["severity"]), ("Headache", 5))

        past = {"description": "Old fever", "severity": 5, "logged_at": local_noon(30).isoformat()}
        r = self.client.post("/api/symptoms", json=past, headers=auth)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(datetime.fromisoformat(r.json()["entry"]["logged_at"]), local_noon(30))

        for body, message in [
            ({"description": "  ", "severity": 5}, "Description must not be empty."),
            ({"description": "Cough", "severity": 0}, "Severity must be between 1 and 10."),
            ({"description": "Cough", "severity": 11}, "Severity must be between 1 and 10."),
            ({"description": "Cough", "severity": "5"}, "whole number from 1 to 10"),
            ({**past, "logged_at": local_noon(31).isoformat()}, "Date must be within the past 30 days."),
            ({**past, "logged_at": "0001-01-01T00:00:00Z"}, "Date must be within the past 30 days."),
            ({**past, "logged_at": local_noon(-1).isoformat()}, "Date and time must not be in the future."),
            ({**past, "logged_at": local_noon(1).replace(tzinfo=None).isoformat()}, "timezone"),
        ]:
            with self.subTest(body=body):
                self.assertError(self.client.post("/api/symptoms", json=body, headers=auth), 400, message)
        self.assertError(self.client.post("/api/symptoms", json={"description": "Cough", "severity": 5}), 401, "Not logged in")

    def test_6_list_symptoms_sorted_by_timestamp(self):
        auth = self.register("P-1001")
        self.register("P-2002")
        base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
        for day, description in [(5, "Fever"), (1, "Headache"), (3, "Cough"), (2, "Nausea"), (4, "Fatigue")]:
            self.add_log("P-1001", description, day, base + timedelta(days=day))
        body = self.client.get("/api/patients/P-1001/symptoms", headers=auth).json()
        self.assertEqual(body["count"], 5)
        self.assertEqual([log["description"] for log in body["logs"]], ["Headache", "Nausea", "Cough", "Fatigue", "Fever"])
        self.assertError(self.client.get("/api/patients/P-2002/symptoms", headers=auth), 403, "your own")
        self.assertError(self.client.get("/api/patients/P-2002/severity-trend", headers=auth), 403, "your own")
        self.assertEqual(self.client.get("/api/patients/p-1001/symptoms", headers=auth).status_code, 200)

    def test_7_severity_trend_last_30_days(self):
        auth = self.register("P-1001")
        for days_ago, severity in [(40, 10), (31, 9), (30, 8), (2, 4), (2, 7), (0, 3)]:
            self.add_log("P-1001", "Headache", severity, local_noon(days_ago))
        trend = self.client.get("/api/patients/P-1001/severity-trend", headers=auth).json()["trend"]
        self.assertEqual(trend, [
            {"day": local_noon(30).date().isoformat(), "avg_severity": 8.0, "entries": 1},
            {"day": local_noon(2).date().isoformat(), "avg_severity": 5.5, "entries": 2},
            {"day": local_noon(0).date().isoformat(), "avg_severity": 3.0, "entries": 1},
        ])

        for days, entries in [(1, 1), (31, 5), (365, 6)]:
            body = self.client.get(f"/api/patients/P-1001/severity-trend?days={days}", headers=auth).json()
            self.assertEqual(sum(row["entries"] for row in body["trend"]), entries)
        for days in (0, 366):
            self.assertError(self.client.get(f"/api/patients/P-1001/severity-trend?days={days}", headers=auth), 400, "days")

        self.add_log("P-1001", "Cough", 10, local_noon(2))
        one = self.client.get("/api/patients/P-1001/severity-trend?symptom=cough", headers=auth).json()["trend"]
        self.assertEqual(one, [{"day": local_noon(2).date().isoformat(), "avg_severity": 10.0, "entries": 1}])
        split = self.client.get("/api/patients/P-1001/severity-trend?by_symptom=true", headers=auth).json()["trend"]
        self.assertEqual([(row["symptom"], row["avg_severity"]) for row in split],
                         [("Cough", 10.0), ("Headache", 8.0), ("Headache", 5.5), ("Headache", 3.0)])

    def test_8_share(self):
        auth = self.register()
        token = self.client.post("/api/share", json={"action": "new"}, headers=auth).json()["share_token"]
        self.assertEqual(self.client.get("/api/me", headers=auth).json()["share_token"], token)
        old, token = token, self.client.post("/api/share", json={"action": "new"}, headers=auth).json()["share_token"]
        self.assertEqual(self.client.get(f"/api/shared/{token}").status_code, 200)
        self.assertError(self.client.get(f"/api/shared/{old}"), 404, "invalid or has been turned off")
        self.assertIsNone(self.client.post("/api/share", json={"action": "stop"}, headers=auth).json()["share_token"])
        self.assertError(self.client.get(f"/api/shared/{token}"), 404, "invalid or has been turned off")

    def test_9_shared_view_for_doctor(self):
        auth = self.register("P-1001")
        self.add_log("P-1001", "Fever", 6, local_noon(1))
        self.add_log("P-1001", "Headache", 4, local_noon(3))
        token = self.client.post("/api/share", json={"action": "new"}, headers=auth).json()["share_token"]
        body = self.client.get(f"/api/shared/{token}").json()
        self.assertEqual(body["patient_id"], "P-1001")
        self.assertEqual([log["description"] for log in body["logs"]], ["Headache", "Fever"])
        self.assertEqual([row["avg_severity"] for row in body["trend"]], [4.0, 6.0])
        fever = self.client.get(f"/api/shared/{token}?symptom=Fever").json()
        self.assertEqual([row["avg_severity"] for row in fever["trend"]], [6.0])
        self.assertError(self.client.get("/api/shared/not-a-real-token"), 404, "invalid or has been turned off")

    def test_10_healthy_day(self):
        auth = self.register("P-1001")
        for _ in range(2):
            self.assertEqual(self.client.post("/api/healthy-days", headers=auth).status_code, 201)
        today = local_noon(0).date().isoformat()
        self.assertEqual(self.client.get("/api/patients/P-1001/symptoms", headers=auth).json()["healthy_days"], [today])
        self.add_log("P-1001", "Fever", 6, local_noon(0))
        self.assertEqual(self.client.get("/api/patients/P-1001/symptoms", headers=auth).json()["healthy_days"], [])
        self.assertError(self.client.post("/api/healthy-days"), 401, "Not logged in")

    def test_11_only_the_page_files_are_served(self):
        home = self.client.get("/")
        self.assertIn("/patient.js", home.text)
        self.assertIn("default-src 'self'", home.headers["content-security-policy"])
        for file, kind in [("patient.js", "text/javascript"), ("api.js", "text/javascript"), ("charts.js", "text/javascript"),
                           ("dom.js", "text/javascript"), ("logic.js", "text/javascript"), ("style.css", "text/css"),
                           ("heart.svg", "image/svg+xml")]:
            with self.subTest(file=file):
                r = self.client.get(f"/{file}")
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.headers["content-type"].startswith(kind))
        for path in ["/healthtrack.db", "/api.py", "/%2e%2e/healthtrack.db", "/..%5chealthtrack.db", "/dashboard.html", "/api/patients"]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/docs").status_code, 200)

    def test_12_bad_requests_get_a_clear_error(self):
        as_json = {"Content-Type": "application/json"}
        self.assertError(self.client.post("/api/login", content="{oops", headers=as_json), 400, "Invalid request")
        self.assertError(self.client.post("/api/login", content="x" * 100_001), 413, "too large")
        self.assertEqual(self.client.post("/api/login", content="x" * 100_000, headers=as_json).status_code, 400)
        self.assertError(self.client.post("/api/login", json={"patient_id": 5, "password": PASSWORD}), 400, "patient_id")
        self.assertError(self.client.post("/api/login", content=iter([b"{}"])), 411, "Content-Length")
        for text in ["\\ud800", "\\u0000a"]:
            body = '{"patient_id": "P-1", "password": "%s12345678"}' % text
            self.assertError(self.client.post("/api/register", content=body, headers=as_json), 400, "can't be saved")
            auth = {**as_json, **self.register(f"P{len(text)}")}
            body = '{"description": "%s", "severity": 5}' % text
            self.assertError(self.client.post("/api/symptoms", content=body, headers=auth), 400, "can't be saved")
        self.assertEqual(self.client.get("/api/shared/none").headers["cache-control"], "no-store")

    def test_13_dashboard_lists_every_patient_but_only_to_this_computer(self):
        self.register("P-1001")
        self.add_log("P-1001", "Fever", 6, local_noon(1))
        client = TestClient(dashboard.app, base_url="http://127.0.0.1:8502")
        self.assertEqual(client.get("/api/patients").json(), {"patients": ["P-1001"]})
        history = client.get("/api/patients/P-1001/symptoms").json()
        self.assertEqual((history["count"], history["healthy_days"]), (1, []))
        self.assertEqual(client.get("/api/patients/P-1001/severity-trend?by_symptom=true").json()["trend"][0]["symptom"], "Fever")
        self.assertIn("/dashboard.js", client.get("/").text)
        self.assertEqual(client.get("/dashboard.js").status_code, 200)
        self.assertEqual(client.get("/api/patients", headers={"Host": "evil.example"}).status_code, 400)
        self.assertEqual(client.get("/api/patients", headers={"Host": "localhost:8502"}).status_code, 200)
        self.assertEqual(client.head("/api/patients").status_code, 200)
        self.assertError(client.get("/nothing"), 404, "Not found")
        self.assertError(client.get("/api/patients/P-1001/severity-trend?by_symptom=abc"), 400, "by_symptom")

    def test_14_a_patient_id_with_a_slash_works_everywhere(self):
        auth = self.register("a/b")
        self.client.post("/api/symptoms", json={"description": "Fever", "severity": 6}, headers=auth)
        dash = TestClient(dashboard.app, base_url="http://127.0.0.1:8502")
        for path in ["/api/patients/a%2Fb/symptoms", "/api/patients/a%2Fb/severity-trend"]:
            self.assertEqual(self.client.get(path, headers=auth).status_code, 200)
            self.assertEqual(dash.get(path).status_code, 200)
        self.assertError(self.client.post("/api/register", json={"patient_id": "..", "password": PASSWORD}), 400, "dots")

    def test_15_repeated_login_attempts_are_blocked_for_a_while(self):
        self.register("P-1001")
        self.register("P-2002")
        def login(password, patient_id="P-1001"):
            return self.client.post("/api/login", json={"patient_id": patient_id, "password": password})
        with patch.object(api, "check_password", side_effect=lambda stored, password: password == PASSWORD):
            for _ in range(api.MAX_ATTEMPTS - 1):
                self.assertEqual(login("wrong-pass").status_code, 401)
            self.assertEqual(login(PASSWORD).status_code, 200)  # a correct password starts the count again
            for _ in range(api.MAX_ATTEMPTS):
                self.assertEqual(login("wrong-pass", " p-1001 ").status_code, 401)
            blocked = login(PASSWORD)
            self.assertError(blocked, 429, "wait 15 minutes")
            self.assertEqual(blocked.headers["retry-after"], "900")
            self.assertEqual(login(PASSWORD, "P-2002").status_code, 200)
            later = api.time.monotonic() + api.ATTEMPT_MINUTES * 60 + 1
            with patch.object(api.time, "monotonic", return_value=later):
                self.assertEqual(login(PASSWORD).status_code, 200)
            self.assertEqual(login("wrong-pass", "x" * 201).status_code, 401)
        self.assertEqual(api.login_attempts, {})

    def test_16_unknown_patients_get_a_real_password_check(self):
        with patch.object(api, "check_password", return_value=True) as check:
            self.assertError(self.client.post("/api/login", json={"patient_id": "nobody", "password": PASSWORD}), 401, "Wrong patient ID")
        check.assert_called_once()

    def test_17_blank_settings_mean_the_safe_defaults(self):
        blank = dict.fromkeys(["HOST", "PORT", "DASHBOARD_PORT", "HEALTHTRACK_DB"], "")
        for module, port in [("api", 8000), ("dashboard", 8502)]:
            with self.subTest(module=module), patch.dict(os.environ, blank), patch("uvicorn.run") as run:
                names = runpy.run_module(module, run_name="__main__")
                self.assertEqual((run.call_args.kwargs["host"], run.call_args.kwargs["port"]), ("127.0.0.1", port))
                self.assertFalse(run.call_args.kwargs["access_log"])
                if module == "api":
                    self.assertTrue(names["DB_PATH"].endswith("healthtrack.db"))


if __name__ == "__main__":
    unittest.main()
