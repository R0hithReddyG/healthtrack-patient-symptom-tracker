import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import api
import healthtrack

PASSWORD = "secret-pass"


def local_noon(days_ago=0):
    return datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.real_db_path = api.DB_PATH
        api.DB_PATH = os.path.join(self.tmp.name, "test.db")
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


if __name__ == "__main__":
    unittest.main()
