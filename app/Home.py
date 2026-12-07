"""Home page of the Defense Supplier-Matching Database web app.

Run from the repo root:
    streamlit run app/Home.py
"""
from __future__ import annotations

import mysql.connector
import streamlit as st

from db import run_query

st.set_page_config(page_title="Defense Supplier-Matching Database", layout="wide")

SUMMARY_SQL = """
SELECT
    (SELECT COUNT(*) FROM company WHERE data_source = 'REAL') AS real_companies,
    (SELECT COUNT(*) FROM company WHERE data_source = 'MOCK') AS mock_shops,
    (SELECT COUNT(*) FROM opportunity) AS notices,
    (SELECT COUNT(*) FROM opportunity WHERE is_open = 1 AND is_biddable = 1) AS open_notices,
    (SELECT SUM(obligation) FROM award_transaction
      WHERE fiscal_year BETWEEN 2022 AND 2026) AS total_obligation,
    (SELECT SUM(obligation) FROM award_transaction
      WHERE fiscal_year BETWEEN 2022 AND 2026
        AND business_size = 'SMALL BUSINESS') AS small_business_obligation
"""


@st.cache_data(ttl=600)
def load_summary() -> dict:
    return run_query(SUMMARY_SQL).iloc[0].to_dict()


st.title("Defense Supplier-Matching Database")
st.write(
    "Find out where Department of Defense manufacturing money goes in New England, "
    "and which small Massachusetts machine shops qualify for open defense contracts."
)

try:
    s = load_summary()
except mysql.connector.Error as err:
    st.error(
        f"Can't reach the database: {err}. Check the DB_ settings in .env, "
        "then run `python etl/check_db.py` to test the connection."
    )
    st.stop()

total = float(s["total_obligation"] or 0)
small = float(s["small_business_obligation"] or 0)

st.subheader("Real federal data")
c1, c2, c3 = st.columns(3)
c1.metric("DoD spending, FY2022–2026", f"${total / 1e9:,.1f}B")
c2.metric("Share to small businesses", f"{100 * small / total:.1f}%" if total else "n/a")
c3.metric("Companies receiving awards", f"{int(s['real_companies']):,}")

st.subheader("Contract notices from SAM.gov")
c4, c5 = st.columns(2)
c4.metric("Notices in our 5 industry codes", f"{int(s['notices']):,}")
c5.metric("Open for bids (as of 2026-11-21)", f"{int(s['open_notices']):,}")

st.subheader("Matching demo")
st.metric("Fictional Massachusetts shops", f"{int(s['mock_shops']):,}")
st.caption(
    "Shops, their certifications and capabilities, contract requirements and bids are "
    "mock data, because real shop certification records aren't public. "
    "Every mock row is tagged MOCK in the database."
)

st.divider()
st.write(
    "Coming next: a spending dashboard, contract-to-shop matching, "
    "shop-to-contract matching, a gap finder and a bid form."
)
