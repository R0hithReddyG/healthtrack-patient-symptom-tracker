import os
from datetime import date, datetime, time, timedelta
from urllib.parse import quote

import pandas as pd
import requests
import streamlit as st

from charts import (ALL, AVERAGE, DAYS, SEVERITY_COLORS, chart_controls, month_chart, page_style, symptom_styles,
                    text_color, trend_chart)

API_URL = os.environ.get("HEALTHTRACK_API", "http://127.0.0.1:8000")
LOCAL_TZ = datetime.now().astimezone().tzinfo
OTHER = "Something else"
SYMPTOMS = {
    "Headache": "🤕", "Fever": "🤒", "Cough": "😷", "Runny nose": "🤧", "Sore throat": "🧣", "Nausea": "🤢",
    "Stomach ache": "😖", "Dizziness": "💫", "Tiredness": "😴", "Body ache": "💪", OTHER: "✏️",
}
NOTES = [
    "Nothing hurts today. Go and enjoy it.",
    "Your body had a good day. Be proud of it.",
    "Days like this are worth noticing. This one's yours.",
    "You feel like yourself today. Do something you love with it.",
    "A good day deserves a smile, so here's one for you.",
]
SMILING_HEART = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 180" width="180" height="162">
<path d="M100 170C42 124 12 92 12 56 12 28 33 10 57 10c19 0 35 11 43 28 8-17 24-28 43-28 24 0 45 18 45 46 0 36-30 68-88 114z" fill="#218349"/>
<circle cx="52" cy="88" r="11" fill="#ff9db0"/><circle cx="148" cy="88" r="11" fill="#ff9db0"/>
<ellipse cx="75" cy="68" rx="7" ry="10" fill="#17324d"/><ellipse cx="125" cy="68" rx="7" ry="10" fill="#17324d"/>
<path d="M72 92q28 34 56 0" fill="none" stroke="#17324d" stroke-width="7" stroke-linecap="round"/></svg>"""


def api(method, path, body=None):
    headers = {"Authorization": f"Bearer {st.session_state.token}"} if "token" in st.session_state else {}
    try:
        response = requests.request(method, API_URL + path, json=body, headers=headers, timeout=10)
    except requests.ConnectionError:
        return None, "Couldn't reach the HealthTrack server. Check your internet connection and try again."
    except requests.Timeout:
        return None, "The server took too long to answer, so we can't tell if that worked. Check your log before trying again."
    try:
        data = response.json()
    except ValueError:
        data = {}

    if response.ok:
        return data, None
    if response.status_code == 401 and "token" in st.session_state:
        log_out("Your session has expired. Please log in again.")
        return None, st.session_state.notice
    if response.status_code >= 500:
        return None, f"Something went wrong on the server (error {response.status_code}). Please try again in a moment."
    details = data.get("details")
    if isinstance(details, dict):
        return None, " ".join(details.values())
    return None, data.get("error", f"The request failed (error {response.status_code}).")


def log_out(notice=None):
    for key in ("token", "patient_id"):
        st.session_state.pop(key, None)
    if notice:
        st.session_state.notice = notice


def log_table(logs):
    if not logs:
        st.info("No symptoms logged yet.")
        return
    df = pd.DataFrame(logs)
    table = pd.DataFrame({
        "When": pd.to_datetime(df["logged_at"]).dt.tz_convert(LOCAL_TZ).dt.strftime("%d %b %Y, %H:%M"),
        "Symptom": df["description"],
        "Severity": df["severity"].astype(str) + " / 10",
    })
    styles = [f"background-color: {SEVERITY_COLORS[s - 1]}; color: {text_color(s)}" for s in df["severity"]]
    st.table(table.style.apply(lambda column: styles, subset=["Severity"]), hide_index=True)


def show_message(state_key):
    kind, text = st.session_state.pop(state_key, (None, None))
    if kind == "error":
        st.error(text)
    elif kind == "success":
        st.success(text)


def show_trend(logs, path):
    choice, period = chart_controls(logs)
    query = {ALL: "?by_symptom=true", AVERAGE: ""}.get(choice, f"?symptom={quote(choice, safe='')}")
    data, error = api("GET", path + query)
    if error:
        st.error(error)
    else:
        trend_chart(data["trend"], choice, symptom_styles(logs), period)


def missing_answer():
    state = st.session_state
    unrated = [name.lower() for name in state.symptoms if not state.get(f"sev-{name}")]
    if not state.symptoms:
        return "Tap at least one symptom first."
    if unrated:
        return f"Tap a number to say how bad it is: {', '.join(unrated)}."
    if not state.current and not state.happened_at:
        return f'Pick a date and time within the past {DAYS} days, or turn on "Current symptom".'


def submit_symptoms():
    state = st.session_state
    if problem := missing_answer():
        state.form_msg = ("error", problem)
        return
    when = {} if state.current else {"logged_at": state.happened_at.astimezone().isoformat()}
    saved = []
    for name in state.symptoms:
        description = state.desc if name == OTHER else name
        _, error = api("POST", "/api/symptoms", {"description": description, "severity": state[f"sev-{name}"], **when})
        if "token" not in state:
            return
        if error:
            done = f"Saved: {', '.join(saved)}. The rest wasn't saved. " if saved else ""
            state.form_msg = ("error", done + error)
            break
        saved.append(description.strip())
    else:
        state.form_msg = ("success", f"Saved: {', '.join(saved)}.")
        state.happened_at = None
    state.symptoms = state.symptoms[len(saved):]


def mark_healthy():
    data, error = api("POST", "/api/healthy-days")
    if "token" not in st.session_state:
        return
    if error:
        st.session_state.form_msg = ("error", error)
    else:
        st.session_state.healthy_today = data["day"]


@st.dialog("That's lovely to hear")
def heart_note(today, healthy_days):
    with st.container(horizontal_alignment="center", key="heart"):
        st.image(SMILING_HEART, alt="A smiling green heart")
    if today in healthy_days:
        month_ago = str(date.fromisoformat(today) - timedelta(days=DAYS))
        count = sum(day >= month_ago for day in healthy_days)
        st.subheader(NOTES[date.fromisoformat(today).toordinal() % len(NOTES)], text_alignment="center")
        st.markdown(f"Today is saved as a healthy day. That makes {count} in the last {DAYS} days.", text_alignment="center")
    else:
        st.subheader("Glad you're feeling better.", text_alignment="center")
        st.markdown("You logged a symptom earlier today, so today stays a symptom day in your history.", text_alignment="center")
    if st.button("Close", width="stretch"):
        st.rerun()


def change_share(action):
    _, error = api("POST", "/api/share", {"action": action})
    if error:
        st.session_state.share_msg = ("error", error)


def doctor_view(share_token):
    st.title("Symptom report")
    path = f"/api/shared/{quote(share_token, safe='')}"
    report, error = api("GET", path)
    if error:
        st.error(error)
        return
    st.caption(f"{report['count']} entries from patient {report['patient_id']}, shared read-only through HealthTrack.")
    month_chart(report["logs"], report["healthy_days"])
    show_trend(report["logs"], path)
    st.subheader("All entries")
    log_table(report["logs"])


def login_page():
    st.title("HealthTrack")
    st.caption("Track your symptoms and share them with your doctor.")
    if "notice" in st.session_state:
        st.warning(st.session_state.pop("notice"))
    login_tab, register_tab = st.tabs(["Log in", "Create account"])
    for tab, path, label in ((login_tab, "/api/login", "Log in"), (register_tab, "/api/register", "Create account")):
        with tab, st.form(path):
            patient_id = st.text_input("Patient ID", max_chars=50, key=f"{path}-id")
            password = st.text_input("Password", type="password", key=f"{path}-pw",
                                     help="At least 8 characters" if path == "/api/register" else None)
            if st.form_submit_button(label, type="primary"):
                data, error = api("POST", path, {"patient_id": patient_id, "password": password})
                if error:
                    st.error(error)
                else:
                    st.session_state.token, st.session_state.patient_id = data["token"], data["patient_id"]
                    st.rerun()


def fetch(path):
    data, error = api("GET", path)
    if "token" not in st.session_state:
        st.rerun()
    if error:
        st.error(error)
    return data


def my_path():
    return f"/api/patients/{quote(st.session_state.patient_id, safe='')}"


def account_sidebar():
    with st.sidebar:
        st.markdown(f"Logged in as **{st.session_state.patient_id}**")
        if st.button("Log out"):
            api("POST", "/api/logout")
            log_out()
            st.rerun()


def current_page():
    st.title("How are you feeling?")
    history = fetch(f"{my_path()}/symptoms")
    today = st.session_state.pop("healthy_today", None)
    if today and history:
        heart_note(today, history["healthy_days"])
    check_in()


def charts_page():
    st.title("Your charts")
    if history := fetch(f"{my_path()}/symptoms"):
        month_chart(history["logs"], history["healthy_days"])
        show_trend(history["logs"], f"{my_path()}/severity-trend")


def logs_page():
    st.title("Your symptom log")
    if history := fetch(f"{my_path()}/symptoms"):
        log_table(history["logs"])
        if me := fetch("/api/me"):
            share_section(me["share_token"])


def check_in():
    with st.container(border=True, key="check-in"):
        st.button("No symptoms, I feel healthy", icon="💚", key="healthy", width="stretch", on_click=mark_healthy)
        chosen = st.pills("Tap everything you feel", SYMPTOMS, selection_mode="multi", key="symptoms",
                          format_func=lambda name: f"{SYMPTOMS[name]} {name}")
        for name in chosen:
            if name == OTHER:
                st.text_area("Describe it in your own words", key="desc", max_chars=500,
                             placeholder="e.g. Tingling in my left hand")
            subject = "it" if name == OTHER else f"the {name.lower()}"
            st.pills(f"How bad is {subject}? 1 is mild, 10 is the worst.", range(1, 11), key=f"sev-{name}")

        today = datetime.now().date()
        if not st.toggle("Current symptom (happening right now)", key="current"):
            st.datetime_input(
                f"Date and time it happened (up to {DAYS} days ago)",
                value=None,
                min_value=datetime.combine(today - timedelta(days=DAYS), time.min),
                max_value=datetime.combine(today, time(23, 59)),
                key="happened_at",
                format="DD/MM/YYYY",
                step=60,
            )
        st.button("Save log", type="primary", on_click=submit_symptoms)
        show_message("form_msg")


def share_section(share_token):
    st.subheader("Share with your doctor")
    if share_token:
        st.write("Your doctor can see your symptom history (read-only) at this private link:")
        app_url = (st.context.url or "http://127.0.0.1:8501/").split("?")[0].removesuffix("logs").replace("/~/+/", "/")
        st.code(f"{app_url}?share={share_token}", language=None)
        new_col, stop_col = st.columns(2)
        new_col.button("Make a new link", on_click=change_share, args=("new",), width="stretch")
        stop_col.button("Stop sharing", on_click=change_share, args=("stop",), width="stretch")
    else:
        st.write("Create a private link your doctor can open to see your symptom history. You can turn it off any time.")
        st.button("Create share link", on_click=change_share, args=("new",))
    show_message("share_msg")


st.set_page_config(page_title="HealthTrack", page_icon="💚")
page_style()
share = st.query_params.get("share")
logged_in = "token" in st.session_state and not share
page = st.navigation([
    st.Page(current_page, title="Current", icon="💚", default=True),
    st.Page(charts_page, title="Charts", icon="📈", url_path="charts"),
    st.Page(logs_page, title="Logs", icon="📋", url_path="logs"),
], position="sidebar" if logged_in else "hidden")
if share:
    doctor_view(share)
elif logged_in:
    account_sidebar()
    page.run()
else:
    login_page()
