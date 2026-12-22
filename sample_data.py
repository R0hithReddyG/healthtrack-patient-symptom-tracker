import random
from contextlib import closing
from datetime import date, datetime, time, timedelta

import healthtrack
from api import DB_PATH, check_password, hash_password

PATIENT_ID, PASSWORD = "test", "test1234"
USUAL_SEVERITY = {"Headache": 5, "Tiredness": 4, "Body ache": 4, "Nausea": 6, "Dizziness": 3}


def random_month():
    cold_started = random.randint(9, 24)
    for days_ago in range(healthtrack.MAX_DAYS_BACK, 0, -1):
        cold_day = cold_started - days_ago
        if 0 <= cold_day < 6:
            symptoms = {"Fever": 9 - cold_day, "Cough": 8 - cold_day, "Sore throat": 7 - cold_day}
        elif random.random() < 0.5:
            names = random.sample(list(USUAL_SEVERITY), random.choice([1, 1, 2]))
            symptoms = {name: USUAL_SEVERITY[name] for name in names}
        else:
            symptoms = {}
        yield date.today() - timedelta(days=days_ago), symptoms


def load_sample(conn):
    patient = healthtrack.get_patient(conn, PATIENT_ID)
    if not patient:
        healthtrack.create_patient(conn, PATIENT_ID, hash_password(PASSWORD))
    elif not check_password(patient["password_hash"], PASSWORD):
        raise SystemExit(f'The patient ID "{PATIENT_ID}" belongs to someone else, so nothing was changed.')
    patient_id = patient["patient_id"] if patient else PATIENT_ID  # may be saved as "Test"
    logs, healthy_days = [], []
    for day, symptoms in random_month():
        for name, severity in symptoms.items():
            when = datetime.combine(day, time(random.randint(8, 21), random.randint(0, 59)))
            logs.append((patient_id, name, severity + random.randint(-1, 1), healthtrack.utc_text(when)))
        if not symptoms and random.random() < 0.85:
            healthy_days.append((patient_id, day.isoformat()))
    with conn:  # all or nothing, so stopping halfway keeps the old entries
        conn.execute("DELETE FROM symptom_logs WHERE patient_id = ?", (patient_id,))
        conn.execute("DELETE FROM healthy_days WHERE patient_id = ?", (patient_id,))
        conn.executemany("INSERT INTO symptom_logs (patient_id, description, severity, logged_at) VALUES (?, ?, ?, ?)", logs)
        conn.executemany("INSERT INTO healthy_days (patient_id, day) VALUES (?, ?)", healthy_days)


if __name__ == "__main__":
    with closing(healthtrack.connect(DB_PATH)) as conn:
        load_sample(conn)
    print(f"Sample profile ready. Patient ID: {PATIENT_ID}  Password: {PASSWORD}")
