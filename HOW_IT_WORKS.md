# How HealthTrack works

HealthTrack has two small web servers that share one database file. Everything is JavaScript, and nothing needs installing except [Node.js](https://nodejs.org) 22.13 or newer.

```mermaid
flowchart LR
    patient([Patient]) --> pages["Patient pages<br/>web/patient.js"]
    doctor([Doctor with share link]) --> pages
    pages -- "JSON requests" --> server["server.js · port 8000"]
    server --> data["healthtrack.js<br/>rules and database queries"]
    clinician([Clinician]) --> dash["Dashboard page<br/>web/dashboard.js"]
    dash -- "JSON requests" --> dserver["dashboard_server.js · port 8502"]
    dserver --> data
    data --> db[("healthtrack.db")]
```

## Start it

Run these in the project folder, each in its own terminal:

```powershell
npm start
```

```powershell
npm run dashboard
```

- Patient app: http://127.0.0.1:8000
- Clinician dashboard: http://127.0.0.1:8502

To fill a demo account (`test` / `test1234`) with a month of made-up entries, run `npm run sample`. It replaces that account's entries every time, and never touches anyone else's. The password is public, so don't use it alongside real patients. Stop a server with `Ctrl+C`.

## What each file does

**Runs on the computer (Node.js)**

| File | Job |
|---|---|
| `server.js` | The patient server. Sends the patient pages and answers every `/api/...` request. |
| `dashboard_server.js` | The dashboard server. Can only read, and only answers this computer. |
| `http.js` | Shared by both servers: reads requests, sends files and JSON, and turns errors into clear messages. |
| `healthtrack.js` | Creates the database tables, checks entries, runs every query, and handles passwords and logins. |
| `sample_data.js` | Fills the demo account. |

**Runs in the browser (`web/`)**

| File | Job |
|---|---|
| `patient.html`, `patient.js` | Log in, Current, Charts and Logs pages, and the doctor's report. |
| `dashboard.html`, `dashboard.js` | The clinician's page: totals, charts, tables and CSV download. |
| `charts.js` | Draws the calendar and line charts for both pages. |
| `api.js` | Sends requests to the server and turns failures into plain sentences. |
| `dom.js` | Small helpers that build page elements. |
| `logic.js` | Dates, colours and calculations. The servers use it too, so both sides follow the same rules. |
| `style.css`, `heart.svg` | The look, and the smiling heart. |

`test/` holds the automated tests. `package.json` defines the `npm` commands.

## What happens when a patient saves a symptom

1. The patient taps **Fever**, then **8**, then **Save log**.
2. `patient.js` checks nothing is missing: a symptom, a number for each one, and a date or "Current symptom".
3. `api.js` sends `POST /api/symptoms` with `{"description": "Fever", "severity": 8}` and the patient's login token.
4. `server.js` uses the token to find out who is asking. No valid token means error 401, and the page goes back to the login screen.
5. `validateEntry` in `healthtrack.js` checks it again: text of 1 to 500 characters, a whole number from 1 to 10, and a date that is not in the future and at most 30 days ago.
6. `addLog` writes one row to the database. The database has its own limits too, as a last safety net.
7. The page shows **Saved: Fever.**

Several symptoms are saved one at a time. If the connection drops halfway, the page says which were saved and leaves only the others selected, so nothing gets logged twice.

## How logging in works

- **Passwords are never stored.** The database keeps a slow one-way hash (`scrypt`), which can check a password but can't be turned back into one.
- **Logging in gives the browser a random token** that it sends with every request. The database stores only a hash of the token.
- **The token lasts 7 days.** The browser forgets it when the tab closes, and refreshing the page keeps you logged in. Logging out ends it straight away.
- **Patients can only see their own data.** Asking for someone else's ID and asking for one that doesn't exist give the same answer, so nobody can find out which IDs are real.

## How sharing with a doctor works

**Create share link** on the Logs page makes a long random address such as `http://127.0.0.1:8000/?share=...`. Anyone with it can view that patient's report without logging in, but can't change anything. **Make a new link** stops the old one working, and **Stop sharing** turns it off.

While the app runs on `127.0.0.1`, the link only opens on this computer. A doctor elsewhere can use it only once the app is hosted online.

## How the charts work

- **Calendar:** each day shows its worst severity. A heart is a healthy day, and a pale day has nothing logged. If a day has both a healthy mark and a symptom, the symptom wins.
- **Line chart:** the server works out the average severity per day. You choose the symptom and the time range, and `charts.js` draws it. Point at the chart to see the numbers.

## The database

Everything is in one file, `healthtrack.db`, created on first start. **Copy that file to back up, and keep it private.** Git ignores it, so it's never uploaded to GitHub.

| Table | Holds |
|---|---|
| `patients` | Patient ID, password hash and current share link |
| `sessions` | Who is logged in (hashed tokens) |
| `symptom_logs` | Every symptom: patient, description, severity and time |
| `healthy_days` | Days marked "No symptoms, I feel healthy" |

It has the same layout as the earlier Python version, so existing accounts, passwords and entries keep working. Times are stored in UTC and shown in local time.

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

Send the token as the header `Authorization: Bearer <token>`. Errors always look like `{"error": "...", "details": {...}}`, where `details` appears only when particular fields are wrong.

## Settings

All optional, set as environment variables:

| Name | Default | Meaning |
|---|---|---|
| `HEALTHTRACK_DB` | `healthtrack.db` in this folder | Where the database is |
| `PORT` | `8000` | Patient server port |
| `HOST` | `127.0.0.1` (this computer only) | Set to `0.0.0.0` when hosting online |
| `DASHBOARD_PORT` | `8502` | Dashboard port |
| `TZ` | the computer's time zone | Set to `Asia/Kolkata` on a hosted server so days match India time |

## Tests

```powershell
npm test
```

The 30 tests use temporary databases, so your real data is never touched. They cover the database, every API address, and the page calculations and error messages. They don't click through the pages, so check those in a browser after changing them.

## Limits to know about

- **Plain HTTP.** Put HTTPS in front before anyone uses it over the internet.
- **The dashboard has no login** and shows every patient, so keep it on the clinician's own computer.
- **Nothing limits password guessing**, and the database file isn't encrypted.
- **Node's built-in SQLite is still marked experimental**, so run `npm test` after upgrading Node.
- **Streamlit Community Cloud can't run this version**, because it only runs Python. Use a host that runs Node.
