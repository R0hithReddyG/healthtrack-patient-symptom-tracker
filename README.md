# HealthTrack 💚

**A gentle, colorful symptom tracker built to make rough days a little easier to log—and good days worth celebrating.**

> **TL;DR:** Patients tap how they feel (`1–10`) or celebrate a healthy day with a smiling heart, explore 30-day trends, and share a private read-only link with their doctor. Clinicians get a local analytics dashboard with CSV export. Everything is JavaScript (**Node.js + SQLite**, no packages to install) with **30 tests**.

**New here? Read [HOW_IT_WORKS.md](HOW_IT_WORKS.md)** for a plain-language tour of every file, the login, sharing, the database and the API.

---

## How it flows

1. **Log in & check in ([`web/patient.js`](web/patient.js)):** Patients sign in, tap symptom pills + severity `1–10` (or pick a past date up to 30 days back), or tap **"No symptoms, I feel healthy"** for a cheerful smiling-heart note.
2. **See the bigger picture ([`web/charts.js`](web/charts.js)):** The **Charts** page shows a 30-day color-coded calendar plus a daily severity trend with a symptom filter and quick ranges (`Past 7/15/30 days` + **`Custom`** dates).
3. **Share safely ([`server.js`](server.js)):** On **Logs**, patients can create or revoke a read-only `?share=<token>` link so their doctor can view the same calendar, chart, and table—no account needed.
4. **Clinician view ([`web/dashboard.js`](web/dashboard.js)):** Runs only on `127.0.0.1`, with KPI cards, symptom frequency, per-entry timelines, and formula-safe CSV downloads.

```mermaid
flowchart LR
    patient([Patient / Doctor ?share=]) --> api["server.js · :8000"]
    api --> data["healthtrack.js · SQLite"]
    clinician([Clinician]) --> dash["dashboard_server.js · :8502"]
    dash --> data
```

---

## Setup & run

Requires **[Node.js](https://nodejs.org) 22.13+**. There is nothing else to install.

```powershell
npm run sample      # optional: loads demo account test / test1234
npm start           # patient app and API at http://127.0.0.1:8000
npm run dashboard   # in a second terminal: clinician dashboard at http://127.0.0.1:8502
npm test            # 30 tests
```

---

## Key decisions

- **JavaScript with no packages:** Node's built-in web server, SQLite and test runner cover everything, so there is nothing to install or keep updated. Trade-off: Node still marks its SQLite module as experimental.
- **Strict API boundary for patients:** The patient pages never touch the database; `server.js` enforces all auth and validation, while the dashboard stays local-only (`127.0.0.1`) and escapes CSV cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r`.
- **Two-layer validation & clean errors:** `validateEntry` returns friendly per-field messages, backed up by SQLite `CHECK` constraints.
- **Real session revocation & anti-enumeration:** Bearer tokens are stored as SHA-256 hashes (7-day expiry) so logout is instant; asking for another or non-existent patient ID always returns `403`.
- **Separate `healthy_days` table:** Keeps "feeling healthy" out of `symptom_logs` so severity averages stay honest; logging a symptom later that day overrides the healthy mark.
- **Accessible & resilient UX:** Severity `1–10` pairs color with numbers, symptoms pair 8 colorblind-safe colors with unique marker shapes, and partial save failures keep only unsaved symptoms selected.
