import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
from datetime import date
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, Field, field_validator

import healthtrack
from pages import add_pages

DB_PATH = os.environ.get("HEALTHTRACK_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "healthtrack.db")

MAX_ATTEMPTS, ATTEMPT_MINUTES = 10, 15

app = FastAPI(title="HealthTrack API")
bearer = HTTPBearer(auto_error=False)


def get_db():
    conn = healthtrack.connect(DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


def current_patient(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                    conn: sqlite3.Connection = Depends(get_db)) -> str:
    patient_id = healthtrack.session_patient(conn, creds.credentials) if creds else None
    if not patient_id:
        raise HTTPException(401, "Not logged in, or your session expired. Log in, then send the token as "
                                 "'Authorization: Bearer <token>'.", headers={"WWW-Authenticate": "Bearer"})
    return patient_id


def own_patient(patient_id: str, me: str = Depends(current_patient),
                conn: sqlite3.Connection = Depends(get_db)) -> str:
    patient = healthtrack.get_patient(conn, patient_id)
    if not patient or patient["patient_id"] != me:
        raise HTTPException(403, "You can only view your own symptom logs.")
    return me


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def check_password(stored: str, password: str) -> bool:
    salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


UNKNOWN_PATIENT = hash_password(secrets.token_hex())  # checked for unknown IDs, so they take as long to refuse as real ones
# shortcut: kept in memory, so a restart clears it. Move it to the database if the API ever runs as several processes.
login_attempts: dict[str, list[float]] = {}
attempts_lock = threading.Lock()


def count_attempt(key: str):
    """Counted before the password is checked, so many guesses sent at once can't slip through."""
    with attempts_lock:
        cutoff = time.monotonic() - ATTEMPT_MINUTES * 60
        for old in [k for k, times in login_attempts.items() if times[-1] <= cutoff]:
            del login_attempts[old]
        recent = [t for t in login_attempts.get(key, []) if t > cutoff]
        if len(recent) >= MAX_ATTEMPTS:
            raise HTTPException(429, f"Too many login attempts. Please wait {ATTEMPT_MINUTES} minutes and try again.",
                                headers={"Retry-After": str(ATTEMPT_MINUTES * 60)})
        login_attempts[key] = [*recent, time.monotonic()]


class Credentials(BaseModel):
    patient_id: str
    password: str

    @field_validator("patient_id", "password")
    @classmethod
    def can_be_saved(cls, text):
        if healthtrack.UNSAVABLE.search(text):
            raise ValueError("Contains characters that can't be saved.")
        return text


class SymptomIn(BaseModel):
    description: Any = Field(None, examples=["Throbbing headache behind the eyes"])
    severity: Any = Field(None, examples=[5])
    logged_at: AwareDatetime | None = None


class ShareIn(BaseModel):
    action: Literal["new", "stop"]


@app.post("/api/register", status_code=201, tags=["auth"])
def register(body: Credentials, conn: sqlite3.Connection = Depends(get_db)):
    patient_id = body.patient_id.strip()
    if not 1 <= len(patient_id) <= 50:
        raise HTTPException(400, "Patient ID must be 1 to 50 characters.")
    if patient_id in (".", ".."):  # browsers treat these as folders in an address, so the history could never load
        raise HTTPException(400, "Patient ID can't be only dots.")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    try:
        healthtrack.create_patient(conn, patient_id, hash_password(body.password))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That patient ID is already registered.")
    return {"message": "Account created.", "patient_id": patient_id, "token": healthtrack.create_session(conn, patient_id)}


@app.post("/api/login", tags=["auth"])
def login(body: Credentials, conn: sqlite3.Connection = Depends(get_db)):
    key = body.patient_id.strip().lower()
    if len(key) > 200:  # far longer than any real ID, so don't remember it
        raise HTTPException(401, "Wrong patient ID or password.")
    count_attempt(key)
    patient = healthtrack.get_patient(conn, body.patient_id.strip())
    if not check_password(patient["password_hash"] if patient else UNKNOWN_PATIENT, body.password) or not patient:
        raise HTTPException(401, "Wrong patient ID or password.")
    with attempts_lock:
        login_attempts.pop(key, None)
    patient_id = patient["patient_id"]
    return {"message": "Logged in.", "patient_id": patient_id, "token": healthtrack.create_session(conn, patient_id)}


@app.post("/api/logout", tags=["auth"])
def logout(creds: HTTPAuthorizationCredentials | None = Depends(bearer), conn: sqlite3.Connection = Depends(get_db)):
    if creds:
        healthtrack.delete_session(conn, creds.credentials)
    return {"message": "Logged out."}


@app.get("/api/me", tags=["auth"])
@app.head("/api/me", include_in_schema=False)
def me(patient_id: str = Depends(current_patient), conn: sqlite3.Connection = Depends(get_db)):
    return {"patient_id": patient_id, "share_token": healthtrack.get_patient(conn, patient_id)["share_token"]}


@app.post("/api/symptoms", status_code=201, tags=["symptoms"])
def add_symptom(body: SymptomIn, patient_id: str = Depends(current_patient),
                conn: sqlite3.Connection = Depends(get_db)):
    errors = healthtrack.validate_entry(body.description, body.severity, body.logged_at)
    if errors:
        raise HTTPException(400, {"error": "Invalid symptom entry.", "details": errors})
    entry = healthtrack.add_log(conn, patient_id, body.description.strip(), body.severity, body.logged_at)
    return {"message": "Symptom entry saved.", "entry": entry}


@app.post("/api/healthy-days", status_code=201, tags=["symptoms"])
def mark_healthy(patient_id: str = Depends(current_patient), conn: sqlite3.Connection = Depends(get_db)):
    day = date.today()
    healthtrack.add_healthy_day(conn, patient_id, day)
    return {"message": "Healthy day saved.", "day": day}


@app.get("/api/patients/{patient_id:path}/symptoms", tags=["symptoms"])
@app.head("/api/patients/{patient_id:path}/symptoms", include_in_schema=False)
def list_symptoms(owner: str = Depends(own_patient), conn: sqlite3.Connection = Depends(get_db)):
    logs = healthtrack.get_logs(conn, owner)
    return {"patient_id": owner, "count": len(logs), "logs": logs,
            "healthy_days": healthtrack.get_healthy_days(conn, owner)}


@app.get("/api/patients/{patient_id:path}/severity-trend", tags=["symptoms"])
@app.head("/api/patients/{patient_id:path}/severity-trend", include_in_schema=False)
def severity_trend(owner: str = Depends(own_patient), days: int = Query(30, ge=1, le=365),
                   symptom: str | None = None, by_symptom: bool = False,
                   conn: sqlite3.Connection = Depends(get_db)):
    trend = healthtrack.severity_trend(conn, owner, days, symptom, by_symptom)
    return {"patient_id": owner, "days": days, "trend": trend}


@app.post("/api/share", tags=["sharing"])
def share(body: ShareIn, patient_id: str = Depends(current_patient), conn: sqlite3.Connection = Depends(get_db)):
    token = secrets.token_urlsafe(24) if body.action == "new" else None
    healthtrack.set_share_token(conn, patient_id, token)
    return {"message": "New share link created. Older links no longer work." if token else "Sharing turned off.",
            "share_token": token}


@app.get("/api/shared/{token}", tags=["sharing"])
@app.head("/api/shared/{token}", include_in_schema=False)
def shared(token: str, symptom: str | None = None, by_symptom: bool = False,
           conn: sqlite3.Connection = Depends(get_db)):
    patient_id = healthtrack.patient_for_token(conn, token)
    if not patient_id:
        raise HTTPException(404, "This share link is invalid or has been turned off.")
    logs = healthtrack.get_logs(conn, patient_id)
    return {"patient_id": patient_id, "count": len(logs), "logs": logs,
            "healthy_days": healthtrack.get_healthy_days(conn, patient_id),
            "trend": healthtrack.severity_trend(conn, patient_id, symptom=symptom, by_symptom=by_symptom)}


add_pages(app, "patient")

if __name__ == "__main__":
    import uvicorn

    # No access log, because it would record working share links.
    uvicorn.run(app, host=os.environ.get("HOST") or "127.0.0.1", port=int(os.environ.get("PORT") or 8000), access_log=False)
