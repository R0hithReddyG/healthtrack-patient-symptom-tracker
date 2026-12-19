import json
import os
import time as clock
import unittest
from datetime import date, datetime, time, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from streamlit.testing.v1 import AppTest

import api
import charts

LOGS = [
    {"id": 1, "patient_id": "P-1001", "description": "Headache", "severity": 4, "logged_at": "2026-12-01T09:00:00.000000+00:00"},
    {"id": 2, "patient_id": "P-1001", "description": "Fever", "severity": 7, "logged_at": "2026-12-03T09:00:00.000000+00:00"},
]
TODAY = date.today()
TREND = [{"day": str(TODAY - timedelta(days=18)), "avg_severity": 4.0, "entries": 1},
         {"day": str(TODAY - timedelta(days=2)), "avg_severity": 7.0, "entries": 1}]


def response(status, body):
    r = requests.Response()
    r.status_code = status
    r._content = body.encode() if isinstance(body, str) else json.dumps(body).encode()
    return r


class FakeApi:
    def __init__(self, submit=None, down=False, share_token=None, healthy_days=()):
        self.healthy_days = list(healthy_days)
        self.submit = response(201, {"message": "Symptom entry saved.", "entry": {}}) if submit is None else submit
        self.down = down
        self.share_token = share_token
        self.calls = []
        self.trend_query = None

    def __call__(self, method, url, json=None, headers=None, timeout=None):
        path = urlsplit(url).path
        query = urlsplit(url).query
        self.calls.append((method, path, json))
        if self.down:
            raise requests.ConnectionError("connection refused")
        if (method, path) == ("POST", "/api/symptoms"):
            submit = self.submit.pop(0) if isinstance(self.submit, list) else self.submit
            if isinstance(submit, Exception):
                raise submit
            return submit
        if path == "/api/healthy-days":
            return response(201, {"message": "Healthy day saved.", "day": str(TODAY)})
        if path == "/api/me":
            return response(200, {"patient_id": "P-1001", "share_token": self.share_token})
        if path == "/api/patients/P-1001/severity-trend":
            self.trend_query = query
            names = ["Headache", "Fever"] if "by_symptom" in query else []
            trend = [{**row, "symptom": name} for row, name in zip(TREND, names)] or TREND
            return response(200, {"patient_id": "P-1001", "days": 30, "trend": trend})
        if path == "/api/patients/P-1001/symptoms":
            return response(200, {"patient_id": "P-1001", "count": len(LOGS), "logs": LOGS,
                                  "healthy_days": self.healthy_days})
        if path == "/api/shared/doctor-link":
            return response(200, {"patient_id": "P-1001", "count": len(LOGS), "logs": LOGS, "trend": TREND,
                                  "healthy_days": self.healthy_days})
        raise AssertionError(f"unexpected API call: {method} {path}")


class PatientAppTest(unittest.TestCase):
    def run_app(self, fake, logged_in=True, query=None, page=""):
        at = AppTest.from_file("patient_app.py", default_timeout=30)
        if logged_in:
            at.session_state["token"] = "test-token"
            at.session_state["patient_id"] = "P-1001"
        for key, value in (query or {}).items():
            at.query_params[key] = value
        with patch("requests.request", fake):
            at.run()
            if page:
                at._page_hash = next(key for key, info in at._registered_pages.items() if info["url_pathname"] == page)
                at.run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        return at

    def click(self, at, label):
        next(b for b in at.button if b.label == label).click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])

    def submit(self, fake, severities=None, text=""):
        severities = severities or {"Headache": 6}
        at = self.run_app(fake)
        with patch("requests.request", fake):
            at.toggle(key="current").set_value(True).run()
            self.assertFalse(at.get("date_time_input"))
            at.pills(key="symptoms").set_value(list(severities)).run()
            for name, severity in severities.items():
                at.pills(key=f"sev-{name}").set_value(severity)
            if "Something else" in severities:
                at.text_area(key="desc").input(text)
            self.click(at, "Save log")
        return at

    def sent(self, fake):
        return [body for method, path, body in fake.calls if (method, path) == ("POST", "/api/symptoms")]

    def charts(self, at):
        return [json.loads(chart.proto.spec) for chart in at.get("vega_lite_chart")]

    def errors(self, at):
        return " ".join(e.value for e in at.error)


    def test_login_page_when_logged_out(self):
        at = self.run_app(FakeApi(), logged_in=False)
        self.assertEqual([t.label for t in at.tabs], ["Log in", "Create account"])

    def test_table_shows_latest_entry_at_bottom(self):
        table = self.run_app(FakeApi(), page="logs").table[0].value
        self.assertEqual(list(table["Symptom"]), ["Headache", "Fever"])
        self.assertEqual(list(table["Severity"]), ["4 / 10", "7 / 10"])

    def test_current_charts_and_logs_are_separate_pages(self):
        for page, title, charts_shown, tables in [("", "How are you feeling?", 0, 0), ("charts", "Your charts", 2, 0),
                                                  ("logs", "Your symptom log", 0, 1)]:
            at = self.run_app(FakeApi(), page=page)
            self.assertEqual(at.title[0].value, title)
            self.assertEqual((len(self.charts(at)), len(at.table)), (charts_shown, tables))

    def test_drop_down_picks_what_the_chart_shows(self):
        fake = FakeApi()
        at = self.run_app(fake, page="charts")
        self.assertEqual(at.selectbox[0].options, ["Headache", "Fever", "All symptoms", "Average of all symptoms"])
        self.assertEqual(fake.trend_query, "symptom=Headache")
        for choice, query in [("Fever", "symptom=Fever"), ("Average of all symptoms", ""),
                              ("All symptoms", "by_symptom=true")]:
            with patch("requests.request", fake):
                at.selectbox[0].set_value(choice).run()
            self.assertFalse(at.exception)
            self.assertEqual(fake.trend_query, query)

        spec = self.charts(at)[1]
        colors = spec["layer"][0]["encoding"]["color"]["scale"]
        self.assertEqual(colors["domain"], ["Headache", "Fever"])
        self.assertEqual(len(set(colors["range"])), 2)
        self.assertEqual(spec["config"]["background"], "white")

    def test_time_range_buttons_and_custom_slider_zoom_the_chart(self):
        fake = FakeApi()
        at = self.run_app(fake, page="charts")
        self.assertEqual(at.pills(key="range").value, "Past 30 days")
        self.assertFalse(at.slider)
        with patch("requests.request", fake):
            at.selectbox[0].set_value("All symptoms").run()
            for button, days in [("Past 7 days", 7), ("Past 15 days", 15), ("Past 30 days", 30)]:
                at.pills(key="range").set_value(button).run()
                encoding = self.charts(at)[1]["layer"][0]["encoding"]
                self.assertEqual(encoding["color"]["scale"]["domain"], ["Headache", "Fever"] if days == 30 else ["Fever"])
                self.assertTrue(encoding["x"]["scale"]["domain"][0].startswith(str(TODAY - timedelta(days=days + 1))))

            at.pills(key="range").set_value("Custom").run()
            self.assertEqual(at.slider(key="period").value, (TODAY - timedelta(days=30), TODAY))
            at.slider(key="period").set_range(TODAY - timedelta(days=15), TODAY - timedelta(days=10)).run()
        self.assertFalse(at.exception)
        self.assertIn("No entries for any symptom", at.info[0].value)

    def test_every_symptom_gets_its_own_look(self):
        styles = charts.symptom_styles([{"description": f"Symptom {i}"} for i in range(30)])
        self.assertEqual(len(set(styles.values())), 31)
        self.assertEqual(len({color for color, _ in list(styles.values())[:8]}), 8)

    def test_share_link_is_shown_when_sharing(self):
        at = self.run_app(FakeApi(share_token="abc123"), page="logs")
        self.assertIn("?share=abc123", at.code[0].value)

    def test_doctor_view_from_share_link(self):
        at = self.run_app(FakeApi(), logged_in=False, query={"share": "doctor-link"})
        self.assertEqual(at.title[0].value, "Symptom report")
        self.assertEqual(list(at.table[0].value["Symptom"]), ["Headache", "Fever"])


    def test_each_tapped_symptom_is_saved_with_its_own_severity(self):
        fake = FakeApi()
        at = self.submit(fake, {"Headache": 4, "Fever": 8, "Something else": 2}, text="Tingling in my left hand")
        self.assertEqual(self.sent(fake), [{"description": "Headache", "severity": 4}, {"description": "Fever", "severity": 8},
                                           {"description": "Tingling in my left hand", "severity": 2}])
        self.assertEqual([s.value for s in at.success], ["Saved: Headache, Fever, Tingling in my left hand."])
        self.assertEqual(at.pills(key="symptoms").value, [])

    def test_save_asks_for_whatever_is_missing(self):
        fake = FakeApi()
        at = self.run_app(fake)
        with patch("requests.request", fake):
            self.click(at, "Save log")
            self.assertIn("Tap at least one symptom", self.errors(at))
            at.pills(key="symptoms").set_value(["Headache", "Fever"]).run()
            at.pills(key="sev-Headache").set_value(3)
            self.click(at, "Save log")
            self.assertEqual(self.errors(at), "Tap a number to say how bad it is: fever.")
        self.assertEqual(self.sent(fake), [])

    def test_if_saving_stops_halfway_only_the_unsaved_symptoms_stay_selected(self):
        saved = response(201, {"message": "Symptom entry saved.", "entry": {}})
        at = self.submit(FakeApi(submit=[saved, requests.ConnectionError("gone")]), {"Headache": 4, "Fever": 8})
        self.assertIn("Saved: Headache. The rest wasn't saved. Couldn't reach", self.errors(at))
        self.assertEqual(at.pills(key="symptoms").value, ["Fever"])
        self.assertEqual(at.pills(key="sev-Fever").value, 8)

    def test_healthy_button_opens_the_heart_note(self):
        for healthy_days, words in [([str(TODAY)], "That makes 1 in the last 30 days."), ([], "You logged a symptom earlier today")]:
            fake = FakeApi(healthy_days=healthy_days)
            at = self.run_app(fake)
            with patch("requests.request", fake):
                self.click(at, "No symptoms, I feel healthy")
            self.assertIn(("POST", "/api/healthy-days", None), fake.calls)
            self.assertIn(words, " ".join(m.value for m in at.markdown))

    def test_month_shows_worst_severity_and_healthy_days(self):
        noon = datetime.combine(TODAY, time(12)).astimezone().isoformat()

        def log(severity):
            return {"description": "Headache", "severity": severity, "logged_at": noon}

        yesterday = str(TODAY - timedelta(days=1))
        with patch("streamlit.altair_chart") as draw:
            charts.month_chart([log(3), log(9), log(5)], [yesterday])
        days = draw.call_args.args[0].to_dict()["datasets"].popitem()[1]
        self.assertEqual(len(days), 31)
        self.assertEqual([day["mark"] for day in days[-3:]], ["", "♥", "9"])
        self.assertEqual(days[-1]["fill"], charts.SEVERITY_COLORS[8])

    def test_calendar_is_the_default_and_needs_a_date(self):
        fake = FakeApi()
        at = self.run_app(fake)
        with patch("requests.request", fake):
            at.pills(key="symptoms").set_value(["Fever"]).run()
            at.pills(key="sev-Fever").set_value(7)
            self.click(at, "Save log")
            self.assertIn("Pick a date and time within the past 30 days", self.errors(at))
            self.assertNotIn("POST", [method for method, _, _ in fake.calls])

            when = datetime.now().replace(second=0, microsecond=0) - timedelta(days=3)
            at.datetime_input(key="happened_at").set_value(when)
            self.click(at, "Save log")
        self.assertEqual(datetime.fromisoformat(self.sent(fake)[0]["logged_at"]), when.astimezone())
        self.assertIsNone(at.datetime_input(key="happened_at").value)

    def test_network_failure_shows_error_and_keeps_text(self):
        at = self.submit(FakeApi(submit=requests.ConnectionError("connection refused")), {"Something else": 5}, text="Dizzy")
        self.assertIn("Couldn't reach the HealthTrack server", self.errors(at))
        self.assertEqual(at.text_area(key="desc").value, "Dizzy")
        self.assertFalse(at.success)

    def test_server_error_shows_error_and_keeps_the_choice(self):
        at = self.submit(FakeApi(submit=response(500, "Internal Server Error")))
        self.assertIn("Something went wrong on the server (error 500)", self.errors(at))
        self.assertEqual(at.pills(key="sev-Headache").value, 6)

    def test_timeout_shows_error(self):
        at = self.submit(FakeApi(submit=requests.ReadTimeout("no answer")))
        self.assertIn("took too long", self.errors(at))

    def test_validation_error_from_api_is_shown(self):
        rejected = response(400, {"error": "Invalid symptom entry.",
                                  "details": {"description": "Description must not be empty."}})
        at = self.submit(FakeApi(submit=rejected), {"Something else": 5}, text="   ")
        self.assertIn("Description must not be empty.", self.errors(at))

    def test_expired_session_returns_to_login(self):
        at = self.submit(FakeApi(submit=response(401, {"error": "Not logged in"})))
        self.assertIn("Your session has expired", " ".join(w.value for w in at.warning))
        self.assertEqual([t.label for t in at.tabs], ["Log in", "Create account"])

    def test_server_down_on_load_still_shows_the_form(self):
        at = self.run_app(FakeApi(down=True))
        self.assertIn("Couldn't reach the HealthTrack server", self.errors(at))
        self.assertIn("Headache", at.pills(key="symptoms").options[0])

    def test_online_version_runs_by_itself_with_a_throwaway_database(self):
        self.addCleanup(getattr(clock, "tzset", lambda: None))
        with patch.dict(os.environ), patch("api.DB_PATH", "must not be used"):
            at = AppTest.from_file("online/streamlit_app.py", default_timeout=60).run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            self.assertIn("made-up details only", at.info[0].value)
            self.assertNotIn(api.DB_PATH, ["must not be used", "healthtrack.db"])
            at.text_input(key="/api/login-id").input("test")
            at.text_input(key="/api/login-pw").input("test1234")
            self.click(at, "Log in")
            self.assertEqual(at.title[0].value, "How are you feeling?")
            self.assertFalse(at.error)


if __name__ == "__main__":
    unittest.main()
