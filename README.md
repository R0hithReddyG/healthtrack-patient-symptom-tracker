# HealthTrack 💚

**A gentle, colorful symptom tracker built to make rough days a little easier to log—and good days worth celebrating.**

> **TL;DR:** Patients tap how they feel (`1–10`) or celebrate a healthy day with a smiling heart, explore 30-day trends, and share a private read-only link with their doctor. Clinicians get a local analytics dashboard with CSV export. The server is Python (**FastAPI + SQLite**), the pages are plain **JavaScript**, and there are **39 tests**.

**New here? Read [HOW_IT_WORKS.md](HOW_IT_WORKS.md)** for a plain-language tour of every file, the login, sharing, the database and the API.

---

## How it flows

1. **Log in & check in ([`web/patient.js`](web/patient.js)):** Patients sign in, tap symptom pills + severity `1–10` (or pick a past date up to 30 days back), or tap **"No symptoms, I feel healthy"** for a cheerful smiling-heart note.
2. **See the bigger picture ([`web/charts.js`](web/charts.js)):** The **Charts** page shows a 30-day color-coded calendar plus a daily severity trend with a symptom filter and quick ranges (`Past 7/15/30 days` + **`Custom`** dates).
3. **Share safely ([`api.py`](api.py)):** On **Logs**, patients can create or revoke a read-only `?share=<token>` link so their doctor can view the same calendar, chart, and table—no account needed.
4. **Clinician view ([`dashboard.py`](dashboard.py), [`web/dashboard.js`](web/dashboard.js)):** Runs only on `127.0.0.1`, with KPI cards, symptom frequency, per-entry timelines, and formula-safe CSV downloads.

```mermaid
flowchart LR
    patient([Patient / Doctor ?share=]) --> pages["web/patient.js · browser"]
    pages -- "JSON + Bearer token" --> api["api.py · FastAPI :8000"]
    clinician([Clinician]) --> dpage["web/dashboard.js · browser"]
    dpage -- JSON --> dash["dashboard.py · FastAPI :8502"]
    api --> data["healthtrack.py · SQLite"]
    dash --> data
```

---

## Setup & run

Requires **Python 3.10+**. [Node.js](https://nodejs.org) 22+ is needed only to run the page tests.

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python sample_data.py       # optional: loads demo account test / test1234
```

If PowerShell blocks the activate step, run `Set-ExecutionPolicy -Scope Process RemoteSigned` first. On macOS or Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`.

```powershell
python api.py               # patient app at http://127.0.0.1:8000, API docs at /docs
python dashboard.py         # in a second terminal, after activating again: clinician dashboard at http://127.0.0.1:8502
```

```powershell
python -m unittest          # 31 server and database tests
npm test                    # 8 page tests
```

---

## Key decisions

- **Python on the server, JavaScript in the browser:** FastAPI gives validation and interactive API docs, and leaves room for data analysis in Python. The pages are plain JavaScript, so there is no framework or build step. Trade-off: two languages, and two sets of tests.
- **SQLite:** One file with nothing to set up, which suits one server and a small number of users. Trade-off: one write at a time, so PostgreSQL would be the next step for a busy public site.
- **Strict API boundary for patients:** The patient pages never touch the database; `api.py` enforces all auth and validation, while the dashboard stays local-only (`127.0.0.1`) and escapes CSV cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r`.
- **Two-layer validation & clean errors:** `validate_entry` returns friendly per-field messages, backed up by SQLite `CHECK` constraints.
- **Real session revocation & patient isolation:** Bearer tokens are stored as SHA-256 hashes (7-day expiry) so logout is instant; asking for another or non-existent patient ID always returns `403`.
- **Separate `healthy_days` table:** Keeps "feeling healthy" out of `symptom_logs` so severity averages stay honest; logging a symptom later that day overrides the healthy mark.
- **Accessible & resilient UX:** Severity `1–10` pairs color with numbers, symptoms pair 8 colors with different marker shapes so color is never the only cue, and partial save failures keep only unsaved symptoms selected.
