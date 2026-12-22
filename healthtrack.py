import hashlib
import re
import secrets
import sqlite3
from datetime import datetime, time, timedelta, timezone

SESSION_DAYS = 7
MAX_DAYS_BACK = 30
UNSAVABLE = re.compile("[\0\ud800-\udfff]")  # SQLite can't store these: empty characters and halves of broken emoji

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    patient_id    TEXT PRIMARY KEY COLLATE NOCASE CHECK (length(trim(patient_id)) > 0),
    password_hash TEXT NOT NULL,
    share_token   TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS symptom_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id  TEXT    NOT NULL CHECK (length(trim(patient_id)) > 0),
    description TEXT    NOT NULL CHECK (length(trim(description)) > 0 AND length(description) <= 500),
    severity    INTEGER NOT NULL CHECK (typeof(severity) = 'integer' AND severity BETWEEN 1 AND 10),
    logged_at   TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS healthy_days (
    patient_id TEXT NOT NULL,
    day        TEXT NOT NULL,
    PRIMARY KEY (patient_id, day)
);
CREATE INDEX IF NOT EXISTS idx_symptom_logs_patient_time ON symptom_logs (patient_id, logged_at);
"""


def symptom_name(description):
    name = description.strip()
    return name[:1].upper() + name[1:].lower()  # not capitalize(): web/logic.js must give the same name


def connect(path):
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.create_function("symptom_name", 1, symptom_name)
    conn.executescript(SCHEMA)
    return conn


def _utc_now(**delta):
    return (datetime.now(timezone.utc) - timedelta(**delta)).isoformat(timespec="microseconds")


def validate_entry(description, severity, logged_at=None):
    errors = {}
    if not isinstance(description, str):
        errors["description"] = "Description is required and must be text."
    elif not description.strip():
        errors["description"] = "Description must not be empty."
    elif len(description.strip()) > 500:
        errors["description"] = "Description must be 500 characters or fewer."
    elif UNSAVABLE.search(description):
        errors["description"] = "Description contains characters that can't be saved."
    if isinstance(severity, bool) or not isinstance(severity, int):
        errors["severity"] = "Severity is required and must be a whole number from 1 to 10."
    elif not 1 <= severity <= 10:
        errors["severity"] = "Severity must be between 1 and 10."
    if logged_at:
        now = datetime.now().astimezone()
        earliest = datetime.combine(now.date() - timedelta(days=MAX_DAYS_BACK), time.min).astimezone()
        if logged_at > now:
            errors["logged_at"] = "Date and time must not be in the future."
        elif logged_at < earliest:
            errors["logged_at"] = f"Date must be within the past {MAX_DAYS_BACK} days."
    return errors


def utc_text(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def add_log(conn, patient_id, description, severity, logged_at=None):
    ts = utc_text(logged_at or datetime.now(timezone.utc))
    with conn:
        cur = conn.execute(
            "INSERT INTO symptom_logs (patient_id, description, severity, logged_at) VALUES (?, ?, ?, ?)",
            (patient_id, description, severity, ts),
        )
    return {"id": cur.lastrowid, "patient_id": patient_id, "description": description,
            "severity": severity, "logged_at": ts}


def get_logs(conn, patient_id):
    rows = conn.execute(
        "SELECT id, patient_id, description, severity, logged_at FROM symptom_logs "
        "WHERE patient_id = ? ORDER BY logged_at, id",
        (patient_id,),
    )
    return [dict(r) for r in rows]


def severity_trend(conn, patient_id, days=30, symptom=None, by_symptom=False):
    symptom_column, group = ("symptom_name(description) AS symptom, ", "symptom, day") if by_symptom else ("", "day")
    rows = conn.execute(
        f"SELECT {symptom_column}date(logged_at, 'localtime') AS day, ROUND(AVG(severity), 2) AS avg_severity, "
        "COUNT(*) AS entries "
        "FROM symptom_logs WHERE patient_id = ? AND date(logged_at, 'localtime') >= date('now', 'localtime', ?) "
        f"AND (? IS NULL OR symptom_name(description) = ?) GROUP BY {group} ORDER BY {group}",
        (patient_id, f"-{days} days", symptom, symptom and symptom_name(symptom)),
    )
    return [dict(r) for r in rows]


def add_healthy_day(conn, patient_id, day):
    with conn:
        conn.execute("INSERT OR IGNORE INTO healthy_days (patient_id, day) VALUES (?, ?)", (patient_id, day.isoformat()))


def get_healthy_days(conn, patient_id):
    rows = conn.execute(
        "SELECT day FROM healthy_days WHERE patient_id = ? "
        "EXCEPT SELECT date(logged_at, 'localtime') FROM symptom_logs WHERE patient_id = ? ORDER BY day",
        (patient_id, patient_id),
    )
    return [r["day"] for r in rows]


def list_patients(conn):
    return [r["patient_id"] for r in conn.execute("SELECT patient_id FROM patients ORDER BY patient_id")]


def create_patient(conn, patient_id, password_hash):
    with conn:
        conn.execute("INSERT INTO patients (patient_id, password_hash) VALUES (?, ?)", (patient_id, password_hash))


def get_patient(conn, patient_id):
    return conn.execute("SELECT * FROM patients WHERE patient_id = ?", (patient_id,)).fetchone()


def set_share_token(conn, patient_id, token):
    with conn:
        conn.execute("UPDATE patients SET share_token = ? WHERE patient_id = ?", (token, patient_id))


def patient_for_token(conn, token):
    row = conn.execute("SELECT patient_id FROM patients WHERE share_token = ?", (token,)).fetchone()
    return row["patient_id"] if row else None


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, patient_id):
    token = secrets.token_urlsafe(32)
    with conn:
        conn.execute("DELETE FROM sessions WHERE created_at <= ?", (_utc_now(days=SESSION_DAYS),))
        conn.execute("INSERT INTO sessions (token_hash, patient_id, created_at) VALUES (?, ?, ?)",
                     (_token_hash(token), patient_id, _utc_now()))
    return token


def session_patient(conn, token):
    row = conn.execute("SELECT patient_id FROM sessions WHERE token_hash = ? AND created_at > ?",
                       (_token_hash(token), _utc_now(days=SESSION_DAYS))).fetchone()
    return row["patient_id"] if row else None


def delete_session(conn, token):
    with conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
