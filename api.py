import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import date
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

import healthtrack

DB_PATH = os.environ.get("HEALTHTRACK_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "healthtrack.db"))

app = FastAPI(title="HealthTrack API")
bearer = HTTPBearer(auto_error=False)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    body = exc.detail if isinstance(exc.detail, dict) else {"error": exc.detail}
    return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc: RequestValidationError):
    details = {next((p for p in e["loc"][1:] if isinstance(p, str)), "body"): e["msg"] for e in exc.errors()}
    return JSONResponse({"error": "Invalid request. See /docs for the expected JSON.", "details": details},
                        status_code=400)


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception):
    return JSONResponse({"error": "Something went wrong on the server."}, status_code=500)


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


class Credentials(BaseModel):
    patient_id: str
    password: str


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
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    try:
        healthtrack.create_patient(conn, patient_id, hash_password(body.password))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That patient ID is already registered.")
    return {"message": "Account created.", "patient_id": patient_id, "token": healthtrack.create_session(conn, patient_id)}


@app.post("/api/login", tags=["auth"])
def login(body: Credentials, conn: sqlite3.Connection = Depends(get_db)):
    patient = healthtrack.get_patient(conn, body.patient_id.strip())
    if not patient or not check_password(patient["password_hash"], body.password):
        raise HTTPException(401, "Wrong patient ID or password.")
    patient_id = patient["patient_id"]
    return {"message": "Logged in.", "patient_id": patient_id, "token": healthtrack.create_session(conn, patient_id)}


@app.post("/api/logout", tags=["auth"])
def logout(creds: HTTPAuthorizationCredentials | None = Depends(bearer), conn: sqlite3.Connection = Depends(get_db)):
    if creds:
        healthtrack.delete_session(conn, creds.credentials)
    return {"message": "Logged out."}


@app.get("/api/me", tags=["auth"])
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


@app.get("/api/patients/{patient_id}/symptoms", tags=["symptoms"])
def list_symptoms(owner: str = Depends(own_patient), conn: sqlite3.Connection = Depends(get_db)):
    logs = healthtrack.get_logs(conn, owner)
    return {"patient_id": owner, "count": len(logs), "logs": logs,
            "healthy_days": healthtrack.get_healthy_days(conn, owner)}


@app.get("/api/patients/{patient_id}/severity-trend", tags=["symptoms"])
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
def shared(token: str, symptom: str | None = None, by_symptom: bool = False,
           conn: sqlite3.Connection = Depends(get_db)):
    patient_id = healthtrack.patient_for_token(conn, token)
    if not patient_id:
        raise HTTPException(404, "This share link is invalid or has been turned off.")
    logs = healthtrack.get_logs(conn, patient_id)
    return {"patient_id": patient_id, "count": len(logs), "logs": logs,
            "healthy_days": healthtrack.get_healthy_days(conn, patient_id),
            "trend": healthtrack.severity_trend(conn, patient_id, symptom=symptom, by_symptom=by_symptom)}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app)
