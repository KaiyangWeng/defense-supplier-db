"""Contract to shops: pick an open contract, see which Massachusetts shops qualify.

Uses the match_shops stored procedure (sql/procedures.sql) for the ranking,
and the same requirement-gap logic as query 7.5 when no shop qualifies.
"""
from __future__ import annotations

from datetime import date

import mysql.connector
import pandas as pd
import streamlit as st

from db import call_procedure, run_query

st.set_page_config(page_title="Contract to shops", layout="wide")

AS_OF_DEFAULT = date(2026, 11, 21)          # mock data snapshot date
DEFAULT_NOTICE = "7ebfd2ba70d14e6999b69d6d73bf1520"  # Valve Assembly, the query 7.1 example

OPPORTUNITIES_SQL = """
SELECT o.notice_id, o.title, o.naics_code, n.title AS naics_title,
       o.response_deadline_utc, COALESCE(i.is_itar_controlled, 0) AS itar
FROM opportunity AS o
JOIN naics_code AS n ON n.naics_code = o.naics_code
LEFT JOIN opportunity_itar AS i ON i.notice_id = o.notice_id
WHERE o.is_open = 1
  AND (EXISTS (SELECT 1 FROM opportunity_cert_requirement AS r WHERE r.notice_id = o.notice_id)
       OR EXISTS (SELECT 1 FROM opportunity_capability_requirement AS r WHERE r.notice_id = o.notice_id))
ORDER BY o.naics_code, o.title
"""

REQUIREMENTS_SQL = """
SELECT 'Certification' AS Type, c.certification_name AS Requirement
FROM opportunity_cert_requirement AS r
JOIN certification AS c ON c.certification_code = r.certification_code
WHERE r.notice_id = %s
UNION ALL
SELECT 'Capability', cap.capability_name
FROM opportunity_capability_requirement AS r
JOIN capability AS cap ON cap.capability_code = r.capability_code
WHERE r.notice_id = %s
ORDER BY type DESC, requirement
"""

# Shops closest to qualifying: fewest missing requirements (same gap logic as query 7.5).
CLOSEST_SQL = """
WITH req AS (
    SELECT 'certification' AS req_type, certification_code AS req_code
    FROM opportunity_cert_requirement WHERE notice_id = %s
    UNION ALL
    SELECT 'capability', capability_code
    FROM opportunity_capability_requirement WHERE notice_id = %s
),
shop AS (
    SELECT uei, company_name, city
    FROM company
    WHERE state_code = 'MA' AND data_source = 'MOCK'
),
gap AS (
    SELECT s.uei, r.req_code
    FROM shop AS s
    CROSS JOIN req AS r
    WHERE (r.req_type = 'certification'
           AND NOT EXISTS (SELECT 1 FROM company_certification AS cc
                           WHERE cc.uei = s.uei
                             AND cc.certification_code = r.req_code
                             AND cc.issued_date <= %s
                             AND cc.expires_date >= %s))
       OR (r.req_type = 'capability'
           AND NOT EXISTS (SELECT 1 FROM company_capability AS cp
                           WHERE cp.uei = s.uei
                             AND cp.capability_code = r.req_code))
)
SELECT s.company_name AS shop, s.city,
       COUNT(*) AS missing,
       GROUP_CONCAT(g.req_code ORDER BY g.req_code SEPARATOR ', ') AS missing_requirements
FROM gap AS g
JOIN shop AS s ON s.uei = g.uei
GROUP BY s.uei, s.company_name, s.city
ORDER BY missing, s.company_name
LIMIT 5
"""


@st.cache_data(ttl=600)
def load_opportunities():
    return run_query(OPPORTUNITIES_SQL)


@st.cache_data(ttl=600)
def load_requirements(notice_id: str):
    return run_query(REQUIREMENTS_SQL, (notice_id, notice_id))


@st.cache_data(ttl=600)
def load_matches(notice_id: str, as_of: date):
    return call_procedure("match_shops", (notice_id, as_of))


@st.cache_data(ttl=600)
def load_closest(notice_id: str, as_of: date):
    return run_query(CLOSEST_SQL, (notice_id, notice_id, as_of, as_of))


st.title("Contract to shops")
st.write("Pick an open defense contract to see which Massachusetts shops meet every requirement, ranked by fit.")

try:
    opps = load_opportunities()
except mysql.connector.Error as err:
    st.error(f"Can't reach the database: {err}. Check the DB_ settings in .env.")
    st.stop()

labels = [f"{row.title} ({row.naics_code})" for row in opps.itertuples()]
ids = list(opps["notice_id"])
default_index = ids.index(DEFAULT_NOTICE) if DEFAULT_NOTICE in ids else 0

left, right = st.columns([3, 1])
choice = left.selectbox(f"Open contract ({len(ids)} with requirements on file)", range(len(ids)),
                        index=default_index, format_func=lambda i: labels[i])
as_of = right.date_input("Certifications valid on", AS_OF_DEFAULT,
                         help="Certifications that expire before this date don't count.")

opp = opps.iloc[choice]
notice_id = opp["notice_id"]

st.subheader(opp["title"])
info = f"NAICS {opp['naics_code']}: {opp['naics_title']}"
if pd.notna(opp["response_deadline_utc"]):
    info += f". Responses due {opp['response_deadline_utc']:%B %d, %Y}."
st.write(info)
if int(opp["itar"]) == 1:
    st.warning("ITAR-controlled. Only shops with a valid ITAR registration can bid.")

reqs = load_requirements(notice_id)
st.write("**Requirements**")
st.dataframe(reqs, hide_index=True, width="stretch")

try:
    matches = load_matches(notice_id, as_of)
except mysql.connector.Error as err:
    st.error(f"Couldn't run match_shops for this contract: {err}")
    st.stop()

if matches.empty:
    st.info(
        f"No Massachusetts shop meets every requirement as of {as_of:%B %d, %Y}. "
        "These shops are closest:"
    )
    closest = load_closest(notice_id, as_of)
    st.dataframe(
        closest.rename(columns={"shop": "Shop", "city": "City", "missing": "Requirements missing",
                                "missing_requirements": "What's missing"}),
        hide_index=True, width="stretch",
    )
else:
    st.write(f"**{len(matches)} qualified shop{'s' if len(matches) != 1 else ''}, ranked**")
    table = matches[["match_rank", "company_name", "city", "naics_points", "performance_points",
                     "headroom_points", "match_score", "won_bids", "decided_bids",
                     "earliest_cert_expiry"]].rename(columns={
        "match_rank": "Rank", "company_name": "Shop", "city": "City",
        "naics_points": "Industry fit (of 40)", "performance_points": "Win rate (of 40)",
        "headroom_points": "Cert headroom (of 20)", "match_score": "Score (of 100)",
        "won_bids": "Bids won", "decided_bids": "Bids decided",
        "earliest_cert_expiry": "Earliest cert expiry",
    })
    st.dataframe(table, hide_index=True, width="stretch")

with st.expander("How the score works"):
    st.write(
        "- **Industry fit (40):** the shop is registered under this contract's NAICS code.\n"
        "- **Win rate (40):** 40 × the share of its decided past bids that it won.\n"
        "- **Cert headroom (20):** every required certification stays valid at least 90 days "
        "after the date above.\n\n"
        "Shops must first hold every required certification (unexpired) and every required "
        "capability. That check is relational division, the same logic as query 7.1."
    )

st.caption("Shops, certifications, capabilities, requirements and bids are mock data. "
           "Contract titles and NAICS codes are real (SAM.gov).")
