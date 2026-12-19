from collections import Counter
from datetime import date, datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st

DAYS = 30
ALL = "All symptoms"
AVERAGE = "Average of all symptoms"
RANGES = {"Past 7 days": 7, "Past 15 days": 15, "Past 30 days": DAYS, "Custom": None}
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SHAPES = ["circle", "square", "triangle-up", "diamond", "triangle-down", "cross", "triangle-right", "triangle-left"]
SEVERITY_COLORS = ["#ffe58f", "#ffd866", "#ffc94a", "#ffb63d", "#ff9f3f", "#fb8547", "#d03f2a", "#c12d42", "#a32047", "#821543"]
HEALTHY, EMPTY, INK = "#218349", "#e1f2fb", "#17324d"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def text_color(severity):
    return "#ffffff" if severity >= 7 else INK


def page_style():
    numbers = "".join(
        f'[class*="st-key-sev-"] [role=radio]:nth-child({severity})'
        f"{{background:{color};border-color:{color};color:{text_color(severity)}}}"
        for severity, color in enumerate(SEVERITY_COLORS, 1)
    )
    st.html(f"""<style>
    .st-key-check-in, [data-testid="stForm"], [data-testid="stMetric"], [data-testid="stTable"] {{background: #fff}}
    [data-testid="stVegaLiteChart"], [data-testid="stTable"] {{border-radius: 16px; overflow: hidden}}
    .st-key-healthy button {{background: {HEALTHY}; border-color: {HEALTHY}; color: #fff; min-height: 3.25rem}}
    .st-key-healthy button:hover, .st-key-healthy button:active {{background: #1a6b3b; color: #fff}}
    .st-key-range [aria-checked=false] {{background: #fff}}
    [data-testid="stSidebarNavLink"] p {{color: #fff}}
    {numbers}
    [class*="st-key-sev-"] [role=radio] {{min-width: 2.75rem}}
    [class*="st-key-sev-"] [role=radio] p {{font-weight: 700}}
    [data-testid="stCaptionContainer"] {{color: #4a6075; opacity: 1}}
    [class*="st-key-sev-"] [role=radio]:hover {{filter: brightness(.95)}}
    [class*="st-key-sev-"] [aria-checked=true] {{box-shadow: 0 0 0 2px #fff, 0 0 0 5px {INK}}}
    [class*="st-key-sev-"] [role=radiogroup]:has([aria-checked=true]) [aria-checked=false] {{opacity: .7}}
    @media (prefers-reduced-motion: no-preference) {{
        .st-key-heart img {{animation: beat .9s ease-out .15s}}
        @keyframes beat {{0%, 50%, 100% {{transform: none}} 25%, 75% {{transform: scale(1.09)}}}}
    }}
    </style>""")


def symptom_names(logs):
    return [log["description"].strip().capitalize() for log in logs]


def symptom_styles(logs):
    styles = {name: (COLORS[i % 8], SHAPES[(i + i // 8) % 8]) for i, name in enumerate(dict.fromkeys(symptom_names(logs)))}
    return {**styles, AVERAGE: ("#191919", "circle")}


def chart_controls(logs):
    st.subheader("Average severity per day")
    first_day, today = date.today() - timedelta(days=DAYS), date.today()
    if not logs:
        return ALL, (first_day, today)
    names = [name for name, _ in Counter(symptom_names(logs)).most_common()]
    choice = st.selectbox("Symptom", [*names, ALL, AVERAGE])
    picked = st.pills("Time range", RANGES, default="Past 30 days", required=True, key="range", persist_state="session")
    if picked == "Custom":
        period = st.slider("Drag either end to pick your dates", first_day, today, (first_day, today),
                           format="DD MMM", key="period")
    else:
        period = today - timedelta(days=RANGES[picked]), today
    st.space("small")
    return choice, period


def show(chart, height, description):
    chart = (
        chart
        .properties(padding={"left": 16, "right": 16, "top": 16, "bottom": 16})
        .configure(background="white", font="'Source Sans', sans-serif")
        .configure_view(stroke=None)
        .configure_axis(labelColor="#4a6075", titleColor="#4a6075", titleFontWeight="normal", titlePadding=10,
                        gridColor="#e6e6e6", labelFontSize=12, titleFontSize=12)
        .configure_axisX(grid=False, labelOverlap="greedy", labelSeparation=16)
        .configure_legend(labelColor=INK, titleColor="#4a6075", titleFontWeight="normal",
                          labelFontSize=12, titleFontSize=12)
    )
    st.altair_chart(chart, width="stretch", height=height, theme=None, alt=description)


def month_chart(logs, healthy_days):
    st.subheader(f"The last {DAYS} days")
    by_day = {}
    for log in logs:
        by_day.setdefault(datetime.fromisoformat(log["logged_at"]).astimezone().date(), []).append(log)

    rows = []
    for days_ago in range(DAYS, -1, -1):
        day = date.today() - timedelta(days=days_ago)
        label = f"{day:%d %b}" if days_ago == DAYS or day.day == 1 else str(day.day)
        fill, ink, mark, note = EMPTY, INK, "", "Nothing logged"
        if entries := by_day.get(day):
            worst = max(log["severity"] for log in entries)
            fill, ink, mark = SEVERITY_COLORS[worst - 1], text_color(worst), str(worst)
            note = ", ".join(f"{log['description'][:40]} {log['severity']}" for log in entries)
        elif str(day) in healthy_days:
            fill, ink, mark, note = HEALTHY, "#ffffff", "♥", "Healthy day"
        rows.append({"week": str(day - timedelta(days=day.weekday())), "weekday": WEEKDAYS[day.weekday()],
                     "label": label.lstrip("0"), "date": f"{day:%d %B %Y}", "fill": fill, "ink": ink, "mark": mark, "note": note})

    df = pd.DataFrame(rows)
    x = alt.X("weekday:O", sort=WEEKDAYS, title=None, scale=alt.Scale(paddingInner=0.06, paddingOuter=0),
              axis=alt.Axis(orient="top", domain=False, ticks=False, labelAngle=0, labelPadding=8))
    y = alt.Y("week:O", axis=None, scale=alt.Scale(paddingInner=0.1, paddingOuter=0))
    base = alt.Chart(df).encode(x=x, y=y, tooltip=[alt.Tooltip("date:N", title="Day"), alt.Tooltip("note:N", title="Logged")])
    ink = alt.Color("ink:N", scale=None)
    lids = base.mark_rect(cornerRadius=14).encode(color=alt.Color("fill:N", scale=None))
    marks = base.mark_text(fontSize=24, fontWeight="bold", dy=5).encode(text="mark:N", color=ink)
    dates = base.mark_text(fontSize=11, align="left", baseline="top", dx=9, dy=7).encode(
        x=x.bandPosition(0), y=y.bandPosition(0), text="label:N", color=ink)
    healthy, unwell = (df["note"] == "Healthy day").sum(), len(df[~df["note"].isin(["Healthy day", "Nothing logged"])])
    show(lids + marks + dates, 80 + 66 * df["week"].nunique(),
         f"Calendar of the last {DAYS} days: {healthy} healthy days and {unwell} days with symptoms")
    st.caption("The number is that day's worst severity. A heart is a healthy day. Pale days have nothing logged.")


def severity_chart(df, x, y, tooltip, styles, description):
    shown = [name for name in styles if name in set(df["symptom"])]
    legend = alt.Legend(title="Symptom") if len(shown) > 1 else None
    color = alt.Color("symptom:N", legend=legend, scale=alt.Scale(domain=shown, range=[styles[n][0] for n in shown]))
    shape = alt.Shape("symptom:N", legend=legend, scale=alt.Scale(domain=shown, range=[styles[n][1] for n in shown]))
    base = alt.Chart(df).encode(x=x, y=y, color=color)
    points = base.mark_point(filled=True, size=90, opacity=1, stroke="white", strokeWidth=1)
    show(base.mark_line(strokeWidth=2) + points.encode(shape=shape, tooltip=tooltip), 380, description)


def trend_chart(trend, choice, styles, period):
    start, end = period
    rows = [row for row in trend if start.isoformat() <= row["day"] <= end.isoformat()]
    if not rows:
        name = "any symptom" if choice in (ALL, AVERAGE) else choice
        st.info(f"No entries for {name} from {start:%d %b} to {end:%d %b}.")
        return
    df = pd.DataFrame(rows)
    if choice != ALL:
        df["symptom"] = choice
    df["day"] = pd.to_datetime(df["day"])
    half_day = pd.Timedelta(hours=12)
    domain = [(pd.Timestamp(start) - half_day).isoformat(), (pd.Timestamp(end) + half_day).isoformat()]
    severity_chart(
        df,
        x=alt.X("day:T", title=None, scale=alt.Scale(domain=domain), axis=alt.Axis(format="%d %b")),
        y=alt.Y("avg_severity:Q", title="Average severity", scale=alt.Scale(domain=[0, 10])),
        tooltip=[
            alt.Tooltip("symptom:N", title="Symptom"),
            alt.Tooltip("day:T", title="Day", format="%d %b %Y"),
            alt.Tooltip("avg_severity:Q", title="Average severity", format=".1f"),
            alt.Tooltip("entries:Q", title="Entries that day"),
        ],
        styles=styles,
        description=f"Line chart of average severity per day from {start:%d %b} to {end:%d %b}: {choice}",
    )
