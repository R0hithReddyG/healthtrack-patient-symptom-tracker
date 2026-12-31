import os
import sqlite3

from fastapi import Depends, FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

import healthtrack
from api import get_db, list_symptoms
from pages import add_pages

app = FastAPI(title="HealthTrack dashboard", docs_url=None, redoc_url=None)


@app.get("/api/patients")
@app.head("/api/patients", include_in_schema=False)
def patients(conn: sqlite3.Connection = Depends(get_db)):
    return {"patients": healthtrack.list_patients(conn)}


@app.get("/api/patients/{patient_id:path}/symptoms")
@app.head("/api/patients/{patient_id:path}/symptoms", include_in_schema=False)
def symptoms(patient_id: str, conn: sqlite3.Connection = Depends(get_db)):
    return list_symptoms(patient_id, conn)


@app.get("/api/patients/{patient_id:path}/severity-trend")
@app.head("/api/patients/{patient_id:path}/severity-trend", include_in_schema=False)
def trend(patient_id: str, symptom: str | None = None, by_symptom: bool = False,
          conn: sqlite3.Connection = Depends(get_db)):
    return {"trend": healthtrack.severity_trend(conn, patient_id, symptom=symptom, by_symptom=by_symptom)}


add_pages(app, "dashboard")
# No login here, so only this computer may use it. Checking the name in the address also stops
# a website that points its own domain at 127.0.0.1 from reading the data.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("DASHBOARD_PORT") or 8502), access_log=False)
