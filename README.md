# HealthTrack

HealthTrack lets patients log their symptoms (what they feel, how bad it is on a 1–10 scale, and when), see their history and a 30-day trend, and share a read-only report with their doctor. A separate dashboard lets a clinician analyse one patient's data.

Everything is Python: a **FastAPI** backend, two **Streamlit** front ends, and **SQLite** through the standard library.

## Requirements covered

| # | Requirement | Where it lives | How it is checked |
|---|---|---|---|
| 1 | Data model for symptom logs: patient ID, description, severity (1–10), timestamp | `symptom_logs` table in [healthtrack.py](healthtrack.py) | `test_healthtrack`: stores and reads back 5 logs with unique timestamps for one patient |
| 2 | API endpoint to submit entries, rejecting an empty description or a severity outside 1–10 | `POST /api/symptoms` in [api.py](api.py), rules in `healthtrack.validate_entry` | `test_api` `test_5`: success message for valid entries, a specific error for each bad field |
| 2b | Log an earlier symptom with a date and time, up to 30 days back | The calendar in [patient_app.py](patient_app.py), shown unless "Current symptom" is switched on, enforced by `validate_entry` through the API | `test_api` `test_5`: 30 days ago accepted; 31 days ago, future times and times without a time zone refused. `test_patient_app`: a date is required and sent |
| 3 | Get all of a patient's logs sorted by timestamp, oldest first | `GET /api/patients/{id}/symptoms` | `test_api` `test_6`: entries inserted out of order come back sorted |
| 4 | Front end to enter symptoms and see them in a table, latest at the bottom | [patient_app.py](patient_app.py). Common symptoms and severities 1–10 are buttons; "Something else" opens a text box | `test_patient_app`: table order, each tapped symptom saved with its own severity, the form clears after a save |
| 5 | Front end shows an error when a submission fails (network or server) | `api()` in [patient_app.py](patient_app.py) | `test_patient_app`: network failure, server error 500, timeout, rejected entry, expired session |
| 6 | Line chart of average severity per day over the last 30 days | `GET /api/patients/{id}/severity-trend` and [charts.py](charts.py), shown in the patient app, the doctor's view and the dashboard. A drop-down picks one symptom, "All symptoms" (one coloured line each) or "Average of all symptoms" (one combined line), and buttons set the time range to the past 7, 15 or 30 days, or Custom, which opens a slider | `test_api` `test_7` (averages, 30-day cut-off, one symptom, split by symptom) and `test_patient_app` (chart, drop-down, time range, colours) |

Beyond the brief: patient accounts with login tokens, read-only share links for doctors, an analysis dashboard ([dashboard.py](dashboard.py)), a "No symptoms, I feel healthy" button, a colour-coded calendar of the last 30 days, and a sample profile ([sample_data.py](sample_data.py)).

## Architecture

```mermaid
flowchart LR
    patient([Patient]) --> app["patient_app.py<br/>Streamlit · :8501"]
    doctor([Doctor with share link]) --> app
    app -- "JSON over HTTP<br/>Bearer token" --> api["api.py<br/>FastAPI · :8000"]
    api --> data["healthtrack.py<br/>data layer"]
    data --> db[("healthtrack.db<br/>SQLite")]
    clinician([Clinician]) --> dash["dashboard.py<br/>Streamlit · :8502"]
    dash --> data
```

| Layer | File | Job |
|---|---|---|
| Data | `healthtrack.py` | Schema, SQL queries, validation rules, login sessions. Standard library only. |
| API | `api.py` | HTTP endpoints, login, permission checks, turning every error into `{"error", "details"}` JSON. |
| Patient UI | `patient_app.py` | Three pages in the sidebar: **Current** (log symptoms or a healthy day), **Charts** (calendar and trend) and **Logs** (history table and share link). Talks only to the API. |
| Analysis UI | `dashboard.py` | Pick a patient, date range and symptom: summary numbers, trend, frequent symptoms, CSV export. Reads the database directly. |
| Shared | `charts.py` | The calendar, symptom drop-down, time range buttons, charts, colours and page styling, used by both Streamlit apps. |

```
api.py               FastAPI app: 10 endpoints
healthtrack.py       data layer (SQLite)
patient_app.py       Streamlit patient app + doctor's read-only view
dashboard.py         Streamlit analysis dashboard
charts.py            shared calendar, drop-down, time range buttons, charts, colours and styling
sample_data.py       creates or refreshes the sample profile
online/              starter and settings for the hosted test version
test_api.py          10 tests: one per API endpoint
test_healthtrack.py  11 tests: data layer and sample profile
test_patient_app.py  21 tests: patient app with a fake API, and the hosted version end to end
.streamlit/config.toml   Streamlit settings: this computer only, no usage stats, colours and fonts
```

## Setup

You need Python 3.10 or newer.

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

On macOS or Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`.

## Running it

Start each part in its own terminal, from the project folder:

```powershell
python api.py                                          # API at http://127.0.0.1:8000 (docs at /docs)
python -m streamlit run patient_app.py                 # patient app at http://127.0.0.1:8501
python -m streamlit run dashboard.py --server.port 8502  # analysis dashboard
```

The database file `healthtrack.db` is created next to the code on first use. Optional settings:

| Variable | Default | Used by |
|---|---|---|
| `HEALTHTRACK_DB` | `healthtrack.db` in the project folder | API, dashboard |
| `HEALTHTRACK_API` | `http://127.0.0.1:8000` | patient app |

**Sample profile:** to see the app with a month of data in it, run

```powershell
python sample_data.py
```

then log in with patient ID `test` and password `test1234`. The entries are random: a cold that fades over six days, some other symptoms, and healthy days. Today is left empty so you can try the buttons. Run it again for a fresh month; it only ever replaces this one profile. The password is public, so never load it into a database that holds real patients.

**Trying the API by hand:** open http://127.0.0.1:8000/docs. Call `POST /api/register`, copy the `token` from the reply, click **Authorize**, paste the token, and every other endpoint can be called from that page.

## Hosted test version

[online/streamlit_app.py](online/streamlit_app.py) runs the patient app on [Streamlit Community Cloud](https://share.streamlit.io), which allows one program per app. It starts the API inside the same process, loads the sample profile into a new temporary database, and then runs `patient_app.py` unchanged. To try it locally:

```powershell
python -m streamlit run online/streamlit_app.py --server.address 127.0.0.1
```

To deploy: choose **Create app** on Streamlit, pick this repository, and set the main file path to `online/streamlit_app.py`. No secrets are needed.

- **It's for testing with made-up details only.** Every restart wipes all accounts and entries.
- **Times are India time (UTC+5:30).** Hosted servers run on UTC, where picking the current time in India would be refused as "in the future". Change the `TZ` line for another time zone.
- **The dashboard isn't hosted.** It has no login and shows every patient, so it stays on the clinician's own computer.
- **After changing** `api.py`, `healthtrack.py` or `charts.py`, choose **Reboot app** in Streamlit so the change is picked up.

## API

| Method | Path | Login needed | What it does |
|---|---|---|---|
| POST | `/api/register` | no | Create an account and return a token |
| POST | `/api/login` | no | Return a new token |
| POST | `/api/logout` | token | End that token's session |
| GET | `/api/me` | token | Patient ID and current share link |
| POST | `/api/symptoms` | token | Save a symptom entry. Optional `logged_at` (with a time zone) for a past symptom, up to 30 days back |
| POST | `/api/healthy-days` | token | Save today as a healthy day |
| GET | `/api/patients/{id}/symptoms` | token (own ID only) | All logs, oldest first, and `healthy_days` |
| GET | `/api/patients/{id}/severity-trend?days=30&symptom=Headache` | token (own ID only) | Average severity per day. Leave out `symptom` for the average across all symptoms, or use `by_symptom=true` for a separate average per symptom |
| POST | `/api/share` | token | `{"action": "new"}` makes a share link (older links stop working), `{"action": "stop"}` turns sharing off |
| GET | `/api/shared/{token}?symptom=Headache` | no (the link is the key) | Read-only logs, healthy days and trend for the doctor; takes the same optional `symptom` and `by_symptom` |

Submitting a symptom:

```json
POST /api/symptoms   {"description": "Headache", "severity": 5}
201 {"message": "Symptom entry saved.", "entry": {"id": 1, "patient_id": "P-1001", "description": "Headache", "severity": 5, "logged_at": "2026-12-19T09:30:00.000000+00:00"}}

POST /api/symptoms   {"description": "", "severity": 11}
400 {"error": "Invalid symptom entry.", "details": {"description": "Description must not be empty.", "severity": "Severity must be between 1 and 10."}}
```

Every error has the same shape: `{"error": "...", "details": {...}}`, where `details` appears only for validation errors. Status codes: 400 bad input, 401 not logged in, 403 not your data, 404 unknown share link, 409 patient ID taken, 500 server error.

## Data model

| Table | Columns | Notes |
|---|---|---|
| `symptom_logs` | `id`, `patient_id`, `description`, `severity`, `logged_at` | Database rules (CHECK constraints) enforce severity 1–10 as a whole number and a description of 1–500 characters. Indexed on `(patient_id, logged_at)`. |
| `healthy_days` | `patient_id`, `day` | Days marked "no symptoms". A day that also has a symptom logged isn't returned as healthy. |
| `patients` | `patient_id`, `password_hash`, `share_token` | Patient IDs are case-insensitive (`P-1001` = `p-1001`). |
| `sessions` | `token_hash`, `patient_id`, `created_at` | Login sessions. Only a SHA-256 hash of each token is stored, and sessions expire after 7 days. |

Timestamps are stored in UTC as ISO 8601 text with a fixed width (`2026-12-19T09:30:00.000000+00:00`), so sorting them as text sorts them by time.

## Testing

```powershell
python -m unittest -v
```

42 tests, about 12 seconds. Each test uses its own temporary database, so `healthtrack.db` is never touched.

- **`test_healthtrack.py` (data layer):** the 5-log requirement, sort order, default timestamps, the validation messages, the database rejecting bad rows by itself, case-insensitive IDs, hashed and expiring sessions, share tokens, healthy days, and the sample profile never replacing a real patient.
- **`test_api.py` (one test per endpoint, through FastAPI's `TestClient`):** each endpoint's success case and its key errors. That covers the empty-description, out-of-range severity and 30-day date messages, sort order, the trend for one symptom, the 30-day boundary of the trend, and refusing another patient's data or a missing token.
- **`test_patient_app.py` (Streamlit's `AppTest`, with a fake in place of the HTTP calls):** what the patient sees. Table order, the calendar, the chart and its drop-down, logging several symptoms at once, logging a past symptom, the healthy-day note, and network failure, server error, timeout, rejected input and expired session all showing the right message and keeping what was entered. One more test starts the hosted version and logs in through its real API.

## Key decisions and trade-offs

- **FastAPI and Streamlit, Python only.** FastAPI gives request validation and interactive docs for free. Streamlit builds the UI in Python with no HTML or JavaScript; one short CSS block in `charts.py` colours the buttons, because Streamlit can't do that itself. The cost is less control over the UI, and Streamlit keeps the login only for the life of the browser tab, so refreshing the page logs the patient out.
- **The patient app only talks to the API.** It never opens the database, so the API is the single place that enforces validation and permissions, and the UI is just another API client. All HTTP failures go through one function (`api()`), which turns them into plain-language messages.
- **SQLite with plain SQL, no ORM.** There's nothing to set up and the queries are easy to read. The 30-day trend is a single `GROUP BY` query. The cost: SQLite handles one write at a time, and schema changes would need hand-written migration code.
- **Validation in two layers.** `validate_entry` gives one clear message per field, and the API and tests share it. The 30-day date limit works the same way: the calendar only offers valid days, and the API checks again. The table's CHECK constraints are a backstop if any code ever skips validation. The API deliberately accepts loosely typed request bodies so that these messages, rather than Pydantic's generic ones, reach the user.
- **Login tokens instead of cookies.** A token is a random 256-bit value, only its hash is stored, and it expires after 7 days. Logging out deletes it straight away; that's the reason for a session table rather than self-contained tokens such as JWTs. Passwords are hashed with `scrypt` from the standard library.
- **Privacy.** Patients can read only their own data. Asking for an ID that doesn't exist gets the same 403 as asking for someone else's, so the API can't be used to discover which patient IDs exist. Share links are long random tokens that the patient can replace or turn off at any time.
- **The dashboard reads the database directly.** It's meant as a local clinician tool, so it has no login. `.streamlit/config.toml` limits it to this computer. Its CSV export escapes text starting with `=`, `+`, `-` or `@`, so a symptom description can't run as a spreadsheet formula.
- **Healthy days have their own table.** Severity must be 1–10, so storing "no symptoms" as a log entry would mean inventing a number and pulling the averages down. A separate table keeps the trend honest. If a patient logs a symptom and a healthy day for the same date, the symptom wins.
- **One entry per symptom.** Tapping several symptoms saves each as its own entry with its own severity. If the connection drops partway, the app says which were saved and keeps only the rest selected, so nothing is logged twice.
- **Severity colours.** Severity runs from honey (1) to dark cherry (10), and the buttons, calendar and table all use the same ten colours. The number is always shown too, so the meaning never depends on colour alone.
- **Symptom colours.** Each symptom keeps its own colour and marker shape in every chart. There are eight colours, chosen to stay apart for colour-blind readers on a white background. From the ninth symptom on, colours repeat with a different marker shape, because more than eight colours are hard to tell apart.
- **Time zones.** Times are stored in UTC. Days for the trend chart are counted in the server's local time zone, which is right when the server and patients share one, and the right thing to revisit for a multi-region deployment.

## Known limitations

- It runs over plain HTTP. A real deployment needs HTTPS in front, for example a reverse proxy.
- Nothing limits repeated login attempts, and the database file isn't encrypted.
- The dashboard has no login, which is acceptable only while it stays limited to this computer.
- A healthy day can only be marked for today, not for a past date.
- Free-text symptoms are grouped only when the text matches exactly, so "headache" and "bad headache" count separately. Capital letters make no difference.

## AI usage

- **Tools:** Claude Code (Anthropic, Claude Opus 5.5 model) in the Claude desktop app.
- **How I used it:** I gave the brief one requirement at a time. Claude Code proposed the approach, wrote the code and tests, and ran checks. I steered the design along the way:
  - The first version was Flask with HTML templates. I asked for a Streamlit dashboard for analysis.
  - I then asked to move everything to FastAPI and Python only, which replaced the HTML, CSS and JavaScript with the Streamlit patient app.
  - I asked for the 30-day trend on the dashboard as well, and for tests covering every API endpoint.
  - I asked for a calendar to log past symptoms, limited to 30 days, and for charts that show one symptom at a time.
  - I asked for a different colour per symptom, an adjustable time range and a light theme.
  - I asked for symptom and severity buttons instead of typing, a healthy button with a smiling heart note, a more colourful design and a sample profile.
  - I asked for quick time range buttons with a custom slider, and for separate Current, Charts and Logs pages.
  - I asked for a hosted version on Streamlit so others can test it.
- **Parts it touched:** all source files (`api.py`, `healthtrack.py`, `patient_app.py`, `dashboard.py`, `charts.py`, `sample_data.py`, `online/streamlit_app.py`), all three test files and this README.
- **How the output was checked:**
  - The automated tests above; all 42 pass.
  - Each requirement was run in a browser: registering, logging symptoms, the table order, the trend chart, share links, and the error messages, with the API stopped to simulate a network failure and with the database made read-only to force a server error.
- **Problems found and fixed during checking:**
  - Chart labels were cut off on narrow screens.
  - On a server running on UTC, the current time in India was refused as "in the future"; checked on Linux before and after the fix.
  - Streamlit's "magic" displayed stray values on the page.
  - The share link crashed when Streamlit didn't know the page URL; the new tests caught this.
  - The test double treated an error response as missing, because a failed `requests.Response` counts as `False` in Python.
- **My own review:** _(fill in: what you tested by hand, what you read through and understood, and anything you changed yourself)_
