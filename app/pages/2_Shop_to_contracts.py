"""Shop to contracts: pick a shop, see the open contracts it qualifies for,
and the ones it is one requirement away from.

Same qualification logic as query 7.1 and the same 100-point score as
match_shops / query 7.6, run from the shop's side instead of the contract's.
"""
from __future__ import annotations

from datetime import date, timedelta

import mysql.connector
import pandas as pd
import streamlit as st

from db import run_query

st.set_page_config(page_title="Shop to contracts", layout="wide")

AS_OF_DEFAULT = date(2026, 11, 21)   # mock data snapshot date
DEFAULT_SHOP = "MOCK00000015"         # Duskhollow Turbine Components Co.

SHOPS_SQL = """
SELECT uei, company_name, city
FROM company
WHERE state_code = 'MA' AND data_source = 'MOCK'
ORDER BY company_name
"""

CERTS_SQL = """
SELECT c.certification_name AS Certification, cc.issued_date AS Issued, cc.expires_date AS Expires,
       IF(cc.issued_date <= %s AND cc.expires_date >= %s, 'Valid', 'Expired') AS Status
FROM company_certification AS cc
JOIN certification AS c ON c.certification_code = cc.certification_code
WHERE cc.uei = %s
ORDER BY Status DESC, c.certification_name
"""

CAPS_SQL = """
SELECT cap.capability_name AS Capability, cp.max_part_size_in AS `Max part size (in)`,
       cp.tolerance_in AS `Tolerance (in)`
FROM company_capability AS cp
JOIN capability AS cap ON cap.capability_code = cp.capability_code
WHERE cp.uei = %s
ORDER BY cap.capability_name
"""

NAICS_SQL = "SELECT naics_code FROM company_naics WHERE uei = %s"

# One row per open contract with requirements: how many requirements this shop misses, and which.
GAPS_SQL = """
WITH req AS (
    SELECT r.notice_id, 'certification' AS req_type, r.certification_code AS req_code,
           c.certification_name AS req_name
    FROM opportunity_cert_requirement AS r
    JOIN certification AS c ON c.certification_code = r.certification_code
    UNION ALL
    SELECT r.notice_id, 'capability', r.capability_code, cap.capability_name
    FROM opportunity_capability_requirement AS r
    JOIN capability AS cap ON cap.capability_code = r.capability_code
),
flag AS (
    SELECT r.notice_id, r.req_name,
           CASE WHEN r.req_type = 'certification' THEN
                EXISTS (SELECT 1 FROM company_certification AS cc
                        WHERE cc.uei = %s AND cc.certification_code = r.req_code
                          AND cc.issued_date <= %s AND cc.expires_date >= %s)
           ELSE
                EXISTS (SELECT 1 FROM company_capability AS cp
                        WHERE cp.uei = %s AND cp.capability_code = r.req_code)
           END AS met
    FROM req AS r
)
SELECT o.notice_id, o.title, o.naics_code, o.response_deadline_utc,
       MAX(COALESCE(i.is_itar_controlled, 0)) AS itar,
       COUNT(*) AS requirements,
       SUM(f.met = 0) AS missing,
       GROUP_CONCAT(CASE WHEN f.met = 0 THEN f.req_name END ORDER BY f.req_name SEPARATOR ', ')
           AS missing_items
FROM flag AS f
JOIN opportunity AS o ON o.notice_id = f.notice_id AND o.is_open = 1
LEFT JOIN opportunity_itar AS i ON i.notice_id = o.notice_id
GROUP BY o.notice_id, o.title, o.naics_code, o.response_deadline_utc
ORDER BY missing, o.title
"""

# Earliest expiry among each contract's required certifications, for the headroom points.
EXPIRY_SQL = """
SELECT r.notice_id, MIN(cc.expires_date) AS earliest_expiry
FROM opportunity_cert_requirement AS r
JOIN company_certification AS cc
  ON cc.certification_code = r.certification_code AND cc.uei = %s
GROUP BY r.notice_id
"""

BIDS_SQL = """
SELECT COUNT(*) AS decided, COALESCE(SUM(outcome = 'won'), 0) AS won
FROM bid
WHERE uei = %s AND outcome IN ('won', 'lost') AND bid_date < %s
"""


@st.cache_data(ttl=600)
def load(sql: str, params: tuple = ()):
    return run_query(sql, params)


st.title("Shop to contracts")
st.write("Pick a Massachusetts shop to see the open defense contracts it qualifies for, "
         "and the ones it could win by closing one gap.")

try:
    shops = load(SHOPS_SQL)
except mysql.connector.Error as err:
    st.error(f"Can't reach the database: {err}. Check the DB_ settings in .env.")
    st.stop()

ueis = list(shops["uei"])
labels = [f"{r.company_name} ({r.city.title()})" for r in shops.itertuples()]
left, right = st.columns([3, 1])
choice = left.selectbox("Shop (80 fictional Massachusetts shops)", range(len(ueis)),
                        index=ueis.index(DEFAULT_SHOP) if DEFAULT_SHOP in ueis else 0,
                        format_func=lambda i: labels[i])
as_of = right.date_input("Certifications valid on", AS_OF_DEFAULT,
                         help="Certifications that expire before this date don't count.")
uei = ueis[choice]

gaps = load(GAPS_SQL, (uei, as_of, as_of, uei))
gaps["missing"] = gaps["missing"].astype(int)
gaps["itar"] = gaps["itar"].astype(int)
qualified = gaps[gaps["missing"] == 0].copy()
one_away = gaps[gaps["missing"] == 1].copy()

m1, m2, m3 = st.columns(3)
m1.metric("Contracts it qualifies for", len(qualified))
m2.metric("One requirement away", len(one_away))
m3.metric("Open contracts checked", len(gaps))

# Score qualified contracts the same way as match_shops: 40 NAICS + 40 win rate + 20 headroom.
if not qualified.empty:
    shop_naics = set(load(NAICS_SQL, (uei,))["naics_code"])
    bids = load(BIDS_SQL, (uei, as_of)).iloc[0]
    win_points = round(40 * int(bids["won"]) / int(bids["decided"]), 1) if int(bids["decided"]) else 0.0
    expiry = load(EXPIRY_SQL, (uei,)).set_index("notice_id")["earliest_expiry"]
    cutoff = as_of + timedelta(days=90)
    qualified["Industry fit (of 40)"] = [40 if n in shop_naics else 0 for n in qualified["naics_code"]]
    qualified["Win rate (of 40)"] = win_points
    qualified["Cert headroom (of 20)"] = [
        20 if (nid not in expiry.index or expiry[nid] >= cutoff) else 0 for nid in qualified["notice_id"]
    ]
    qualified["Score (of 100)"] = (qualified["Industry fit (of 40)"] + qualified["Win rate (of 40)"]
                                   + qualified["Cert headroom (of 20)"])
    qualified = qualified.sort_values(["Score (of 100)", "title"], ascending=[False, True])

def due(col: pd.Series) -> pd.Series:
    return col.apply(lambda d: f"{d:%b %d, %Y}" if pd.notna(d) else "")

st.subheader("Contracts it qualifies for")
if qualified.empty:
    st.info("This shop doesn't meet every requirement of any open contract on this date. "
            "See the contracts it's closest to below.")
else:
    st.dataframe(
        pd.DataFrame({
            "Contract": qualified["title"], "NAICS": qualified["naics_code"],
            "Responses due": due(qualified["response_deadline_utc"]),
            "ITAR": qualified["itar"].map({1: "Yes", 0: ""}),
            "Industry fit (of 40)": qualified["Industry fit (of 40)"],
            "Win rate (of 40)": qualified["Win rate (of 40)"],
            "Cert headroom (of 20)": qualified["Cert headroom (of 20)"],
            "Score (of 100)": qualified["Score (of 100)"],
        }),
        hide_index=True, width="stretch",
    )

st.subheader("One requirement away")
if one_away.empty:
    st.write("No open contract is exactly one requirement away for this shop.")
else:
    st.dataframe(
        pd.DataFrame({
            "Contract": one_away["title"], "NAICS": one_away["naics_code"],
            "Responses due": due(one_away["response_deadline_utc"]),
            "Missing": one_away["missing_items"],
        }),
        hide_index=True, width="stretch",
    )
    top = one_away["missing_items"].value_counts().head(1)
    st.write(f"Getting **{top.index[0]}** would unlock {int(top.iloc[0])} of these contracts.")

st.subheader("What this shop has")
c1, c2 = st.columns(2)
with c1:
    st.write("**Certifications**")
    st.dataframe(load(CERTS_SQL, (as_of, as_of, uei)), hide_index=True, width="stretch")
with c2:
    st.write("**Capabilities**")
    st.dataframe(load(CAPS_SQL, (uei,)), hide_index=True, width="stretch")

st.caption("Shops, certifications, capabilities, requirements and bids are mock data. "
           "Contract titles and NAICS codes are real (SAM.gov).")