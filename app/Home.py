"""Flight Delays & Weather - Streamlit front end (navigation router).

Run from the project root:   .venv\\Scripts\\streamlit run app/Home.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # app/ (for `db`, `ui`)

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Flight Delays & Weather", page_icon=":material/flight_takeoff:", layout="wide")

from ui import sidebar_status  # noqa: E402

pages = {
    "Overview": [
        st.Page("views/overview.py", title="Home", icon=":material/home:", default=True),
    ],
    "Explore the data": [
        st.Page("views/query_workload.py", title="Query workload", icon=":material/table_view:"),
    ],
    "Physical design": [
        st.Page("views/plan_lab.py", title="Plan lab", icon=":material/science:"),
        st.Page("views/experiment_results.py", title="Experiment results", icon=":material/monitoring:"),
    ],
    "Data": [
        st.Page("views/data_pipeline.py", title="Data pipeline", icon=":material/account_tree:"),
    ],
}

nav = st.navigation(pages)
sidebar_status()
nav.run()
