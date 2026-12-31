# How HealthTrack works

HealthTrack is a mix of two languages:

- **Python runs on the server.** It handles logins, checks every entry and talks to the database, using [FastAPI](https://fastapi.tiangolo.com).
- **JavaScript runs in the browser.** It shows the pages, reacts to taps and draws the charts.

They talk by sending each other small JSON messages. Two servers, one for patients and one for the clinician, share one database file.

```mermaid
flowchart LR
    patient([Patient]) --> pages["Patient pages<br/>web/patient.js"]
    doctor([Doctor with share link]) --> pages
    pages -- "JSON requests" --> server["api.py · port 8000"]
    server --> data["healthtrack.py<br/>rules and database queries"]
    clinician([Clinician]) --> dash["Dashboard page<br/>web/dashboard.js"]
    dash -- "JSON requests" --> dserver["dashboard.py · port 8502"]
    dserver --> data
    data --> db[("healthtrack.db")]
```

## Start it

You need Python 3.10 or newer. The first time, run this in the project folder:

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

If PowerShell blocks the activate step, run `Set-ExecutionPolicy -Scope Process RemoteSigned` first. On macOS or Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`.

Then start each server in its own terminal, running `.venv\Scripts\activate` first in each:

```powershell
python api.py
```

```powershell
python dashboard.py
```

- Patient app: http://127.0.0.1:8000
- Clinician dashboard: http://127.0.0.1:8502
- API docs you can try out: http://127.0.0.1:8000/docs

To fill a demo account (`test` / `test1234`) with a month of made-up entries, run `python sample_data.py`. It replaces that account's entries every time, and never touches anyone else's. The password is public, so don't use it alongside real patients. Stop a server with `Ctrl+C`.

## What each file does

**Runs on the server (Python)**

| File | Job |
|---|---|
| `api.py` | The patient server. Answers every `/api/...` request, and handles passwords. |
| `dashboard.py` | The dashboard server. Can only read, and only answers this computer. |
| `pages.py` | Used by both servers: sends the files in `web/` to the browser, refuses oversized requests and turns errors into JSON. |
| `healthtrack.py` | Creates the database tables, checks entries, runs every query, and keeps track of logins. |
| `sample_data.py` | Fills the demo account. |
| `requirements.txt` | The Python packages to install. |

**Runs in the browser (JavaScript, in `web/`)**

| File | Job |
|---|---|
| `patient.html`, `patient.js` | Log in, Current, Charts and Logs pages, and the doctor's report. |
| `dashboard.html`, `dashboard.js` | The clinician's page: totals, charts, tables and CSV download. |
| `charts.js` | Draws the calendar and line charts for both pages. |
| `api.js` | Sends requests to the server and turns failures into plain sentences. |
| `dom.js` | Small helpers that build page elements. |
| `logic.js` | Dates, colours and calculations. |
| `style.css`, `heart.svg` | The look, and the smiling heart. |

**Tests:** `test_api.py` and `test_healthtrack.py` check the server. `test/web.test.js` checks the pages' calculations and error messages, and `package.json` lets `npm test` run it.

## What happens when a patient saves a symptom

1. The patient taps **Fever**, then **8**, then **Save log**.
2. `patient.js` checks nothing is missing: a symptom, a number for each one, and a date or "Current symptom".
3. `api.js` sends `POST /api/symptoms` with `{"description": "Fever", "severity": 8}` and the patient's login token.
4. `api.py` uses the token to find out who is asking. No valid token means error 401, and the page goes back to the login screen.
5. `validate_entry` in `healthtrack.py` checks it again: text of 1 to 500 characters, a whole number from 1 to 10, and a date that is not in the future and at most 30 days ago.
6. `add_log` writes one row to the database. The database has its own limits too, as a last safety net.
7. The page shows **Saved: Fever.**

Several symptoms are saved one at a time. If the connection drops halfway, the page says which were saved and leaves only the others selected, so nothing gets logged twice.

## How logging in works

- **Passwords are never stored.** The database keeps a slow one-way hash (`scrypt`), which can check a password but can't be turned back into one.
- **Logging in gives the browser a random token** that it sends with every request. The database stores only a hash of the token.
- **The token lasts 7 days.** The browser forgets it when the tab closes, and refreshing the page keeps you logged in. Logging out ends it straight away.
- **Password guessing is limited.** After 10 failed tries for one patient ID, login for that ID is blocked until 15 minutes have passed since the earlier tries. Restarting the server clears the count. Someone could use this to lock a patient out for a while, but anyone already logged in stays logged in.
- **Patients can only see their own data.** Asking for someone else's ID and asking for one that doesn't exist give the same answer. Signing up does reveal whether an ID is already taken.

## How sharing with a doctor works

**Create share link** on the Logs page makes a long random address such as `http://127.0.0.1:8000/?share=...`. Anyone with it can view that patient's report without logging in, but can't change anything. **Make a new link** stops the old one working, and **Stop sharing** turns it off.

While the app runs on `127.0.0.1`, the link only opens on this computer. A doctor elsewhere can use it only once the app is hosted online.

## How the charts work

- **Calendar:** each day shows its worst severity. A heart is a healthy day, and a pale day has nothing logged. If a day has both a healthy mark and a symptom, the symptom wins.
- **Line chart:** the server works out the average severity per day. You choose the symptom and the time range, and `charts.js` draws it. Point at the chart to see the numbers, or open **Show as a table**.

## The database

Everything is in one file, `healthtrack.db`, created the first time it's needed. **Copy that file to back up, and keep it private.** Git ignores it, so it's never uploaded to GitHub.

| Table | Holds |
|---|---|
| `patients` | Patient ID, password hash and current share link |
| `sessions` | Who is logged in (hashed tokens) |
| `symptom_logs` | Every symptom: patient, description, severity and time |
| `healthy_days` | Days marked "No symptoms, I feel healthy" |

Times are stored in UTC and shown in local time.

## The API

| Method and address | Login | What it does |
|---|---|---|
| `POST /api/register` | no | Create an account from `patient_id` and `password` |
| `POST /api/login` | no | Get a token |
| `POST /api/logout` | token | End the session |
| `GET /api/me` | token | Your patient ID and share link token |
| `POST /api/symptoms` | token | Save `description`, `severity` and an optional `logged_at` |
| `POST /api/healthy-days` | token | Mark today as healthy |
| `GET /api/patients/{id}/symptoms` | token | All your entries, oldest first, and healthy days |
| `GET /api/patients/{id}/severity-trend` | token | Average per day. Options: `days`, `symptom`, `by_symptom=true` |
| `POST /api/share` | token | `{"action": "new"}` or `{"action": "stop"}` |
| `GET /api/shared/{token}` | no | The doctor's read-only report |

Send the token as the header `Authorization: Bearer <token>`. Errors look like `{"error": "...", "details": {...}}`, where `details` appears only when particular fields are wrong.

## Settings

All optional, set as environment variables:

| Name | Default | Meaning |
|---|---|---|
| `HEALTHTRACK_DB` | `healthtrack.db` in this folder | Where the database is. **When hosting online, point this at permanent storage, or every update or restart can erase all accounts and entries.** |
| `PORT` | `8000` | Patient server port |
| `HOST` | `127.0.0.1` (this computer only) | Set to `0.0.0.0` when hosting online |
| `DASHBOARD_PORT` | `8502` | Dashboard port |
| `TZ` | the computer's time zone | Set to `Asia/Kolkata` on a hosted Linux server so days match India time. Don't set it on Windows |

## Tests

```powershell
python -m unittest
```

```powershell
npm test
```

The first runs 31 tests of the server and database. The second runs 8 tests of the page code and needs [Node.js](https://nodejs.org) 22 or newer; the app itself doesn't. They use temporary databases, so your real data is never touched. They don't click through the pages, so check those in a browser after changing them.

## Limits to know about

- **Plain HTTP.** Put HTTPS in front before anyone uses it over the internet.
- **The dashboard has no login** and shows every patient, so keep it on the clinician's own computer.
- **The database file isn't encrypted**, so protect the computer or server it's on.
- **SQLite saves one thing at a time.** That's fine for one server and a small number of users. PostgreSQL would suit a busy public site better.
