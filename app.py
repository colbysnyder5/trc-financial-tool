"""Rural Hospital Financial Simulator: Streamlit entry point.

Start it from the project folder with:

    python -m streamlit run app.py --server.address 127.0.0.1
"""

import streamlit as st

from ingestion.load_sample_data import ensure_sample_data
from storage import Database
from ui import pages

st.set_page_config(page_title="Rural Financial Simulator", layout="wide")

db = Database()
ensure_sample_data(db)

st.sidebar.title("Rural Financial Simulator")
# Real (imported) hospitals first, then the fictional samples.
hospitals = db.list_hospitals().sort_values(["is_sample", "name"])
labels = dict(zip(hospitals["hospital_id"], hospitals["name"]))
hospital_id = st.sidebar.selectbox(
    "Hospital",
    options=list(labels),
    format_func=lambda hid: labels[hid],
    key="hospital_id",
)
page = st.sidebar.radio("Navigation", list(pages.PAGES), key="page")
st.sidebar.caption(
    "Prototype. Public CMS cost report data and fictional samples only. "
    "No patient or nonpublic data."
)

st.title("Rural Hospital Financial Simulator")
pages.PAGES[page](db, hospital_id)
