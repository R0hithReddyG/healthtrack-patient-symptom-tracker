import os
import runpy
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

import streamlit as st
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
PORT = 8001

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ["HEALTHTRACK_API"] = f"http://127.0.0.1:{PORT}"
if hasattr(time, "tzset"):
    os.environ["TZ"] = "IST-5:30"
    time.tzset()


@st.cache_resource(show_spinner="Starting HealthTrack...")
def start_api():
    import api
    import healthtrack
    from sample_data import load_sample

    api.DB_PATH = str(Path(tempfile.mkdtemp()) / "healthtrack.db")
    with closing(healthtrack.connect(api.DB_PATH)) as conn:
        load_sample(conn)
    server = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=PORT, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while thread.is_alive() and not server.started:
        time.sleep(0.05)
    return server


start_api()
runpy.run_path(str(ROOT / "patient_app.py"))
if "token" not in st.session_state and "share" not in st.query_params:
    st.info("This is a test version. Log in with patient ID **test** and password **test1234**, or create an account. "
            "Please use made-up details only: everything is cleared whenever the app restarts.")
