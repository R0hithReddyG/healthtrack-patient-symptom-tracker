# HealthTrack 💚

**A gentle, colorful symptom tracker built to make rough days a little easier to log—and good days worth celebrating.**

> **TL;DR:** Patients tap how they feel (`1–10`) or celebrate a healthy day with a smiling heart, explore 30-day trends (with a **Custom** date slider), and share a private read-only link with their doctor. Clinicians get a local analytics dashboard with CSV export. Everything is pure Python (**FastAPI + Streamlit + SQLite**) with **42 tests**.

---

## How it flows

1. **Log in & check in ([`patient_app.py`](patient_app.py)):** Patients sign in (`POST /api/login`), tap symptom pills + severity `1–10` (or pick a past date up to 30 days back), or tap **"No symptoms, I feel healthy"** for a cheerful smiling-heart note.
2. **See the bigger picture ([`charts.py`](charts.py)):** The **Charts** page renders a 30-day color-coded calendar plus a daily severity trend chart with a symptom filter and quick range pills (`Past 7/15/30 days` + **`Custom`** slider).
3. **Share safely ([`api.py`](api.py)):** On **Logs**, patients can generate or revoke a read-only `?share=<token>` link so their doctor can view the same calendar, chart, and table—no account needed.
4. **Clinician view ([`dashboard.py`](dashboard.py)):** Reads SQLite directly on `127.0.0.1` for KPI cards, symptom frequency, per-entry timelines, and formula-safe CSV downloads.

```mermaid
flowchart LR
    patient([Patient / Doctor ?share=]) --> app["patient_app.py · :8501"]
    app -- "HTTP + Bearer token" --> api["api.py · :8000"]
    api --> data["healthtrack.py · SQLite"]
    clinician([Clinician]) --> dash["dashboard.py · :8502"]
    dash --> data
```

<details>
<summary><strong>Files in this repo (including GitHub &amp; hosting extras)</strong></summary>

| File | What it does |
|---|---|
| [`healthtrack.py`](healthtrack.py) | SQLite schema (`patients`, `sessions`, `symptom_logs`, `healthy_days`), `CHECK` constraints, `validate_entry`, and query helpers. |
| [`api.py`](api.py) | 10 FastAPI endpoints (`/api/register`, `/api/login`, `/api/symptoms`, `/api/healthy-days`, `/api/share`, etc.) with `scrypt` password hashing. |
| [`patient_app.py`](patient_app.py) | 3-page patient UI (**Current**, **Charts**, **Logs**) + unauthenticated `?share=` doctor view; talks only to `api.py`. |
| [`charts.py`](charts.py) | Shared Altair 30-day calendar, symptom/severity palettes, **`Custom`** date-range slider, and CSS styling. |
| [`dashboard.py`](dashboard.py) | Local clinician dashboard reading SQLite directly, with 7-day trend deltas and CSV export. |
| [`sample_data.py`](sample_data.py) | Seeds a demo `test` / `test1234` month of symptoms and healthy days (never overwrites real accounts). |
| [`test_healthtrack.py`](test_healthtrack.py), [`test_api.py`](test_api.py), [`test_patient_app.py`](test_patient_app.py) | 42 isolated unit, API, and Streamlit `AppTest` tests. |
| [`.gitignore`](.gitignore), [`requirements.txt`](requirements.txt), [`.streamlit/config.toml`](.streamlit/config.toml) | GitHub-ready hygiene: ignores `*.db` and `.venv/`, pins packages, and configures the light teal theme on `127.0.0.1`. |
| [`online/streamlit_app.py`](online/streamlit_app.py), [`online/.streamlit/config.toml`](online/.streamlit/config.toml) | Single-process launcher for Streamlit Community Cloud (runs FastAPI in a background thread with a temporary seeded DB). |

</details>

---

## Setup & run

Requires **Python 3.10+**.

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python sample_data.py   # optional: loads demo account test / test1234
```

Run each component in its own terminal:

```powershell
python api.py                                          # API + Swagger docs at http://127.0.0.1:8000/docs
python -m streamlit run patient_app.py                 # Patient & share app at http://127.0.0.1:8501
python -m streamlit run dashboard.py --server.port 8502  # Clinician dashboard at http://127.0.0.1:8502
```

- **Hosted demo locally:** `python -m streamlit run online/streamlit_app.py --server.address 127.0.0.1`
- **Run tests (42 tests):** `python -m unittest -v`

---

## Key decisions

- **Pure Python (FastAPI + Streamlit + SQLite):** Keeps the stack approachable and zero-setup. Trade-off: Streamlit resets `st.session_state` on page refresh, and SQLite handles one write at a time.
- **Strict API boundary for patients:** `patient_app.py` never touches the database; `api.py` enforces all auth and validation, while `dashboard.py` stays local-only (`127.0.0.1`) and escapes CSV cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r`.
- **Two-layer validation & clean errors:** `SymptomIn` accepts `Any` for `description` and `severity` so invalid values reach `validate_entry` and return friendly per-field messages, backed up by SQLite `CHECK` constraints.
- **Real session revocation & anti-enumeration:** Bearer tokens are stored as SHA-256 hashes (7-day expiry) so logout is instant; asking for another or non-existent patient ID always returns `403`.
- **Separate `healthy_days` table:** Keeps "feeling healthy" out of `symptom_logs` so severity averages stay honest; logging a symptom later that day overrides the healthy mark.
- **Accessible & resilient UX:** Severity `1–10` pairs color with numbers, symptoms pair 8 colorblind-safe colors with unique marker shapes, and partial save failures keep only unsaved symptoms selected.

---

## AI usage

- **Tool used:** **Google Antigravity (Gemini)**.
- **How I used it:** Built the app iteratively feature by feature—from the SQLite data layer and FastAPI routes to the warm pill-based UI, the **Custom** chart range slider in [`charts.py`](charts.py), the GitHub/Streamlit Cloud config files ([`.gitignore`](.gitignore), [`requirements.txt`](requirements.txt), [`online/`](online/streamlit_app.py)), the 42-test suite, and this README.
- **Parts touched:** All source files, deployment/config files, all three test files, and `README.md`.
- **What I verified & rectified:**
  1. **Timezone mismatch on hosted Linux:** Hosted UTC servers rejected current India local time (`UTC+5:30`) as "in the future." Fixed by setting `TZ="IST-5:30"` in [`online/streamlit_app.py`](online/streamlit_app.py) and normalizing local timezone checks in [`healthtrack.py`](healthtrack.py).
  2. **Clipped chart labels & broken share URLs:** Added chart padding/greedy label spacing in [`charts.py`](charts.py) and cleaned up `st.context.url` handling in [`patient_app.py`](patient_app.py) when generating doctor share links.
  3. **`requests.Response` truthiness in tests:** 4xx/5xx `Response` objects evaluate to `False` in Python, which broke test mocks until fixed with an explicit `is None` check in [`test_patient_app.py`](test_patient_app.py).
  4. **Manual checks:** Tested registration/login, multi-symptom logging, the **Custom** chart slider, doctor share links, dashboard CSV export, and stopping the API mid-save to confirm error messages and state recovery.
