import os
import sqlite3
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import healthtrack
import sample_data


def setUpModule():
    # Tests that read "today" twice would fail if midnight fell in between, so wait it out.
    now = datetime.now()
    left = (datetime.combine(now.date() + timedelta(days=1), datetime.min.time()) - now).total_seconds()
    if left < 20:
        time.sleep(left + 1)


class DataLayerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "test.db")
        self.conn = healthtrack.connect(self.path)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_stores_and_retrieves_five_logs_with_unique_timestamps(self):
        start = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
        entries = [("Headache", 4), ("Nausea", 6), ("Fatigue", 3), ("Dizziness", 7), ("Chest tightness", 9)]
        for i, (description, severity) in enumerate(entries):
            healthtrack.add_log(self.conn, "P-1001", description, severity, start + timedelta(hours=i))
        healthtrack.add_log(self.conn, "P-2002", "Cough", 2, start)

        self.conn.close()
        self.conn = healthtrack.connect(self.path)
        logs = healthtrack.get_logs(self.conn, "P-1001")

        self.assertEqual(len(logs), 5)
        self.assertEqual(len({log["logged_at"] for log in logs}), 5)
        self.assertEqual([(log["description"], log["severity"]) for log in logs], entries)
        self.assertTrue(all(log["patient_id"] == "P-1001" for log in logs))
        self.assertEqual(logs[0]["logged_at"], "2026-12-01T08:00:00.000000+00:00")

    def test_logs_come_back_in_time_order_whatever_the_insert_order(self):
        base = datetime(2026, 12, 1, tzinfo=timezone.utc)
        for day in (3, 1, 2):
            healthtrack.add_log(self.conn, "P-1001", f"Day {day}", 5, base + timedelta(days=day))
        self.assertEqual([log["description"] for log in healthtrack.get_logs(self.conn, "P-1001")],
                         ["Day 1", "Day 2", "Day 3"])

    def test_timestamp_defaults_to_now_in_utc(self):
        before = datetime.now(timezone.utc)
        logged_at = datetime.fromisoformat(healthtrack.add_log(self.conn, "P-1001", "Cough", 2)["logged_at"])
        self.assertTrue(before <= logged_at <= datetime.now(timezone.utc))
        self.assertEqual(logged_at.utcoffset(), timedelta(0))

    def test_validate_entry_gives_one_message_per_bad_field(self):
        self.assertEqual(healthtrack.validate_entry("Headache", 5), {})
        self.assertEqual(healthtrack.validate_entry("  ", 5), {"description": "Description must not be empty."})
        self.assertEqual(healthtrack.validate_entry("Headache", 11), {"severity": "Severity must be between 1 and 10."})
        self.assertEqual(set(healthtrack.validate_entry(None, True)), {"description", "severity"})

    def test_database_rejects_invalid_rows_even_without_validation(self):
        for bad in [("P-1001", "Headache", 0), ("P-1001", "Headache", 11), ("P-1001", "Headache", 5.5),
                    ("P-1001", "   ", 5), ("P-1001", "x" * 501, 5), ("", "Headache", 5), (None, "Headache", 5)]:
            with self.subTest(row=bad), self.assertRaises(sqlite3.IntegrityError):
                healthtrack.add_log(self.conn, *bad)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM symptom_logs").fetchone()[0], 0)

    def test_patient_ids_are_case_insensitive(self):
        healthtrack.create_patient(self.conn, "P-1001", "hash")
        with self.assertRaises(sqlite3.IntegrityError):
            healthtrack.create_patient(self.conn, "p-1001", "hash")
        self.assertEqual(healthtrack.get_patient(self.conn, "p-1001")["patient_id"], "P-1001")

    def test_sessions_store_only_a_hash_and_expire(self):
        token = healthtrack.create_session(self.conn, "P-1001")
        self.assertEqual(healthtrack.session_patient(self.conn, token), "P-1001")
        stored = self.conn.execute("SELECT token_hash FROM sessions").fetchone()[0]
        self.assertNotEqual(stored, token)

        old = (datetime.now(timezone.utc) - timedelta(days=healthtrack.SESSION_DAYS + 1)).isoformat()
        with self.conn:
            self.conn.execute("UPDATE sessions SET created_at = ?", (old,))
        self.assertIsNone(healthtrack.session_patient(self.conn, token))

    def test_sessions_last_seven_days(self):
        token = healthtrack.create_session(self.conn, "P-1001")
        for days, patient in [(6, "P-1001"), (8, None)]:
            with self.conn:
                self.conn.execute("UPDATE sessions SET created_at = ?",
                                  (healthtrack.utc_text(datetime.now(timezone.utc) - timedelta(days=days)),))
            self.assertEqual(healthtrack.session_patient(self.conn, token), patient)
        healthtrack.create_session(self.conn, "P-2002")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)  # the expired one is deleted

    def test_symptom_names_match_the_pages(self):
        for text, name in [(" sore THROAT ", "Sore throat"), ("\ufb02u", "FLu"), ("", "")]:
            self.assertEqual(healthtrack.symptom_name(text), name)

    def test_deleted_session_stops_working(self):
        token = healthtrack.create_session(self.conn, "P-1001")
        healthtrack.delete_session(self.conn, token)
        self.assertIsNone(healthtrack.session_patient(self.conn, token))

    def test_share_token_lookup(self):
        healthtrack.create_patient(self.conn, "P-1001", "hash")
        healthtrack.set_share_token(self.conn, "P-1001", "abc")
        self.assertEqual(healthtrack.patient_for_token(self.conn, "abc"), "P-1001")
        healthtrack.set_share_token(self.conn, "P-1001", None)
        self.assertIsNone(healthtrack.patient_for_token(self.conn, "abc"))

    def test_a_day_with_symptoms_is_not_a_healthy_day(self):
        today, yesterday = date.today(), date.today() - timedelta(days=1)
        for day in (today, yesterday, yesterday):
            healthtrack.add_healthy_day(self.conn, "P-1001", day)
        self.assertEqual(healthtrack.get_healthy_days(self.conn, "P-1001"), [str(yesterday), str(today)])
        healthtrack.add_log(self.conn, "P-1001", "Headache", 4)
        self.assertEqual(healthtrack.get_healthy_days(self.conn, "P-1001"), [str(yesterday)])

    def test_sample_profile_can_be_reloaded_but_never_replaces_a_real_patient(self):
        for _ in range(2):
            sample_data.load_sample(self.conn)
            logs = healthtrack.get_logs(self.conn, "test")
            times = [datetime.fromisoformat(log["logged_at"]) for log in logs]
            self.assertTrue(all(not healthtrack.validate_entry(log["description"], log["severity"], when)
                                for log, when in zip(logs, times)))
            self.assertLessEqual({"Fever", "Cough", "Sore throat"}, {log["description"] for log in logs})
            self.assertTrue(18 <= len(logs) <= 66)

        with self.conn:
            self.conn.execute("UPDATE patients SET password_hash = ?", (sample_data.hash_password("their own password"),))
        with self.assertRaises(SystemExit):
            sample_data.load_sample(self.conn)
        self.assertEqual(healthtrack.get_logs(self.conn, "test"), logs)

    def test_sample_profile_is_all_or_nothing_and_ignores_capital_letters(self):
        healthtrack.create_patient(self.conn, "Test", sample_data.hash_password("test1234"))
        sample_data.load_sample(self.conn)
        logs = healthtrack.get_logs(self.conn, "Test")
        self.assertTrue(logs)
        self.conn.execute("CREATE TEMP TRIGGER stop BEFORE INSERT ON healthy_days BEGIN SELECT RAISE(ABORT, 'stopped'); END")
        with patch.object(sample_data.random, "random", return_value=0.6), self.assertRaises(sqlite3.IntegrityError):
            sample_data.load_sample(self.conn)
        self.assertEqual(healthtrack.get_logs(self.conn, "Test"), logs)


if __name__ == "__main__":
    unittest.main()
