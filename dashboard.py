import os
from contextlib import closing
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

import healthtrack
from charts import ALL, AVERAGE, chart_controls, month_chart, page_style, severity_chart, symptom_styles, trend_chart

DB_PATH = os.environ.get("HEALTHTRACK_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "healthtrack.db"))
LOCAL_TZ = datetime.now().astimezone().tzinfo
WHEN_FORMAT = "D MMM YYYY, HH:mm"

st.set_page_config(page_title="HealthTrack analysis", page_icon="💚", layout="wide")
page_style()
st.title("Patient analysis")

with closing(healthtrack.connect(DB_PATH)) as conn:
    patients = healthtrack.list_patients(conn)
    patient_id = st.sidebar.selectbox("Patient", patients) if patients else None
    logs = healthtrack.get_logs(conn, patient_id) if patient_id else []
    healthy_days = healthtrack.get_healthy_days(conn, patient_id) if patient_id else []

if not patients:
    st.info("No patients yet. Register and log symptoms in the HealthTrack patient app first.")
    st.stop()
if not logs:
    st.info(f"Patient {patient_id} hasn't logged any symptoms yet.")
    st.stop()

df = pd.DataFrame(logs)
df["when"] = pd.to_datetime(df["logged_at"]).dt.tz_convert(LOCAL_TZ).dt.tz_localize(None)
df["symptom"] = df["description"].map(healthtrack.symptom_name)

first, last = df["when"].min().date(), df["when"].max().date()
picked = st.sidebar.date_input("Date range", (first, last), min_value=first, max_value=last)
start, end = picked if len(picked) == 2 else (first, last)
df = df[(df["when"].dt.date >= start) & (df["when"].dt.date <= end)]
if df.empty:
    st.info("No entries in this date range.")
    st.stop()
st.caption(f"Patient **{patient_id}**, {start:%d %b %Y} to {end:%d %b %Y}")

end_of_range = pd.Timestamp(end) + pd.Timedelta(days=1)
last7 = df.loc[df["when"] >= end_of_range - pd.Timedelta(days=7), "severity"]
prev7 = df.loc[df["when"].between(end_of_range - pd.Timedelta(days=14), end_of_range - pd.Timedelta(days=7),
                                  inclusive="left"), "severity"]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Entries", len(df), border=True, height="stretch")
c2.metric("Average severity", f"{df['severity'].mean():.1f} / 10", border=True, height="stretch")
c3.metric("Worst severity", f"{df['severity'].max()} / 10", border=True, height="stretch")
c4.metric(
    "Last 7 days avg",
    f"{last7.mean():.1f} / 10" if len(last7) else "No entries",
    delta=f"{last7.mean() - prev7.mean():+.1f}" if len(last7) and len(prev7) else None,
    delta_color="inverse",
    border=True,
    height="stretch",
    help="Average severity in the last 7 days of the selected range. "
         "The arrow shows the change from the 7 days before (red = getting worse).",
)

month_chart(logs, healthy_days)
choice, period = chart_controls(logs)
styles = symptom_styles(logs)
symptom = None if choice in (ALL, AVERAGE) else choice
with closing(healthtrack.connect(DB_PATH)) as conn:
    trend = healthtrack.severity_trend(conn, patient_id, symptom=symptom, by_symptom=choice == ALL)
trend_chart(trend, choice, styles, period)
st.caption("One point per day: the average severity of that day's entries. Uses the time range buttons above, not the date range in the sidebar.")

st.subheader(f"{symptom or ALL}: every entry in the sidebar's date range")
chosen = df[df["symptom"] == symptom] if symptom else df
if chosen.empty:
    st.info(f"No entries for {symptom} in this date range.")
else:
    severity_chart(
        chosen,
        x=alt.X("when:T", title=None,
                scale=alt.Scale(domain=[pd.Timestamp(start).isoformat(), end_of_range.isoformat()])),
        y=alt.Y("severity:Q", title="Severity", scale=alt.Scale(domain=[0, 10])),
        tooltip=[
            alt.Tooltip("when:T", title="When", format="%d %b %Y, %H:%M"),
            alt.Tooltip("description:N", title="Symptom"),
            alt.Tooltip("severity:Q", title="Severity"),
        ],
        styles=styles,
        description=f"Line chart of symptom severity over time for patient {patient_id}",
    )

st.subheader("Symptoms by frequency")
by_symptom = (
    df.groupby("symptom")
    .agg(times=("id", "count"), avg=("severity", "mean"), worst=("severity", "max"), last=("when", "max"))
    .sort_values(["times", "avg"], ascending=False)
    .reset_index()
)
st.dataframe(by_symptom, hide_index=True, column_config={
    "symptom": "Symptom",
    "times": st.column_config.NumberColumn("Times logged"),
    "avg": st.column_config.NumberColumn("Avg severity", format="%.1f"),
    "worst": st.column_config.NumberColumn("Worst"),
    "last": st.column_config.DatetimeColumn("Last logged", format=WHEN_FORMAT),
})

st.subheader("All entries")
entries = df.sort_values("when", ascending=False)[["when", "description", "severity"]]
st.dataframe(entries, hide_index=True, column_config={
    "when": st.column_config.DatetimeColumn("When", format=WHEN_FORMAT),
    "description": st.column_config.TextColumn("Symptom"),
    "severity": st.column_config.NumberColumn("Severity"),
})
csv = entries.assign(description=entries["description"].str.replace(r"^([=+\-@\t\r])", r"'\1", regex=True))
st.download_button("Download CSV", csv.to_csv(index=False), file_name=f"{patient_id}_symptoms.csv", mime="text/csv")
