"""Register your shop: describe a machine shop and see which open contracts it can bid on.

Nothing is written to the database. The shop lives only in st.session_state, and
the comparison runs in Python on rows loaded with SELECTs. The eligibility rule is
the same as query 7.1 and match_shops: the shop must hold every required
certification (issued_date <= date <= expires_date) and every required capability.
"""
from __future__ import annotations

from datetime import date, timedelta

import mysql.connector
import pandas as pd
import streamlit as st

from db import run_query

st.set_page_config(page_title="Register your shop", layout="wide")

AS_OF_DEFAULT = date(2026, 11, 21)   # mock data snapshot date
HEADROOM_DAYS = 90                    # same as match_shops
NAME_MAX, CITY_MAX = 100, 60          # input length limits

US_STATES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
    "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
    "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT",
    "VT", "VA", "WA", "WV", "WI", "WY",
]

NAICS_SQL = """
SELECT naics_code, title
FROM naics_code
WHERE in_scope = 1
ORDER BY naics_code
"""

CAPABILITIES_SQL = """
SELECT capability_code, capability_name
FROM capability
ORDER BY capability_name
"""

CERTIFICATIONS_SQL = """
SELECT certification_code, certification_name, validity_months
FROM certification
ORDER BY certification_name
"""

# Open contracts with at least one requirement on file (same filter as the other pages).
OPPORTUNITIES_SQL = """
SELECT o.notice_id, o.title, o.naics_code, o.response_deadline_utc,
       COALESCE(i.is_itar_controlled, 0) AS itar
FROM opportunity AS o
LEFT JOIN opportunity_itar AS i ON i.notice_id = o.notice_id
WHERE o.is_open = 1
  AND (EXISTS (SELECT 1 FROM opportunity_cert_requirement AS r WHERE r.notice_id = o.notice_id)
       OR EXISTS (SELECT 1 FROM opportunity_capability_requirement AS r WHERE r.notice_id = o.notice_id))
ORDER BY o.title
"""

# Every requirement of every contract, one row each.
REQUIREMENTS_SQL = """
SELECT r.notice_id, 'certification' AS req_type, r.certification_code AS req_code,
       c.certification_name AS req_name
FROM opportunity_cert_requirement AS r
JOIN certification AS c ON c.certification_code = r.certification_code
UNION ALL
SELECT r.notice_id, 'capability', r.capability_code, cap.capability_name
FROM opportunity_capability_requirement AS r
JOIN capability AS cap ON cap.capability_code = r.capability_code
"""


@st.cache_data(ttl=600)
def load(sql: str) -> pd.DataFrame:
    return run_query(sql)


def clean_text(value: str, max_len: int) -> str:
    """Strip whitespace, collapse inner runs of spaces, and cut to max_len characters."""
    return " ".join(value.split())[:max_len]


def evaluate(opps: pd.DataFrame, reqs: pd.DataFrame, shop_naics: set[str], shop_caps: set[str],
             shop_certs: dict[str, tuple[date, date]], as_of: date) -> pd.DataFrame:
    """One row per contract: what the shop is missing, plus the fit and headroom points.

    shop_certs maps certification_code -> (issued, expires). A certification counts
    only if issued <= as_of <= expires, the same rule as query 7.1 and match_shops.
    """
    valid_certs = {code for code, (issued, expires) in shop_certs.items() if issued <= as_of <= expires}
    cutoff = as_of + timedelta(days=HEADROOM_DAYS)
    rows = []
    for opp in opps.itertuples():
        mine = reqs[reqs["notice_id"] == opp.notice_id]
        missing = []
        cert_expiries = []
        for r in mine.itertuples():
            if r.req_type == "certification":
                if r.req_code in valid_certs:
                    cert_expiries.append(shop_certs[r.req_code][1])
                else:
                    missing.append(r.req_name)
            elif r.req_code not in shop_caps:
                missing.append(r.req_name)
        rows.append({
            "notice_id": opp.notice_id,
            "title": opp.title,
            "naics_code": opp.naics_code,
            "response_deadline_utc": opp.response_deadline_utc,
            "itar": int(opp.itar),
            "requirements": len(mine),
            "missing": len(missing),
            "missing_items": ", ".join(sorted(missing)),
            "industry_fit": 40 if opp.naics_code in shop_naics else 0,
            # Like match_shops: 20 if no cert is required, or the earliest one lasts 90+ days.
            "headroom": 20 if (not cert_expiries or min(cert_expiries) >= cutoff) else 0,
        })
    return pd.DataFrame(rows, columns=[
        "notice_id", "title", "naics_code", "response_deadline_utc", "itar", "requirements",
        "missing", "missing_items", "industry_fit", "headroom",
    ])


def due(col: pd.Series) -> pd.Series:
    return col.apply(lambda d: f"{d:%b %d, %Y}" if pd.notna(d) else "")


st.title("Register your shop")
st.write("Describe your machine shop to see which open defense contracts you can bid on, "
         "and which ones you're one requirement away from.")
st.info("Nothing you enter is saved. Your shop stays in this browser session only, "
        "and the database is only read, never changed.")

try:
    naics = load(NAICS_SQL)
    caps = load(CAPABILITIES_SQL)
    certs = load(CERTIFICATIONS_SQL)
    opps = load(OPPORTUNITIES_SQL)
    reqs = load(REQUIREMENTS_SQL)
except mysql.connector.Error as err:
    st.error(f"Can't reach the database: {err}. Check the DB_ settings in .env.")
    st.stop()

naics_label = dict(zip(naics["naics_code"], naics["naics_code"] + " " + naics["title"]))
cap_label = dict(zip(caps["capability_code"], caps["capability_name"]))
cert_label = dict(zip(certs["certification_code"], certs["certification_name"]))
cert_months = dict(zip(certs["certification_code"], certs["validity_months"].astype(int)))

with st.form("register"):
    c1, c2, c3 = st.columns([3, 2, 1])
    name = c1.text_input("Shop name", max_chars=NAME_MAX)
    city = c2.text_input("City", max_chars=CITY_MAX)
    state = c3.selectbox("State", US_STATES, index=US_STATES.index("MA"))
    shop_naics = st.multiselect("Industry codes (NAICS)", list(naics_label), format_func=naics_label.get)
    shop_caps = st.multiselect("Capabilities", list(cap_label), format_func=cap_label.get)
    shop_cert_codes = st.multiselect("Certifications", list(cert_label), format_func=cert_label.get)
    as_of = st.date_input("Eligibility date", AS_OF_DEFAULT,
                          help="Certifications must be valid on this date.")
    submitted = st.form_submit_button("Find contracts", type="primary")

if submitted:
    clean_name = clean_text(name, NAME_MAX)
    if not clean_name:
        st.error("Enter a shop name.")
    else:
        st.session_state["reg_shop"] = {
            "name": clean_name,
            "city": clean_text(city, CITY_MAX),
            "state": state if state in US_STATES else "MA",
            "naics": [c for c in shop_naics if c in naics_label],
            "caps": [c for c in shop_caps if c in cap_label],
            "certs": [c for c in shop_cert_codes if c in cert_label],
            "as_of": as_of,
        }
        # A new submission gets a fresh certificate-date table.
        st.session_state["reg_version"] = st.session_state.get("reg_version", 0) + 1

shop = st.session_state.get("reg_shop")
if shop is None:
    st.caption("Shops, certifications, capabilities and requirements are mock data. "
               "Contract titles and NAICS codes are real (SAM.gov).")
    st.stop()

as_of = shop["as_of"]
where = ", ".join(p for p in (shop["city"], shop["state"]) if p)
st.subheader(shop["name"] + (f" ({where})" if where else ""))

shop_certs: dict[str, tuple[date, date]] = {}
if shop["certs"]:
    st.write("**Certification dates** (edit them to match your certificates)")
    default_issued = as_of - timedelta(days=182)   # about 6 months before the eligibility date
    cert_table = pd.DataFrame({
        "code": shop["certs"],
        "Certification": [cert_label[c] for c in shop["certs"]],
        "Issued": [default_issued] * len(shop["certs"]),
        "Expires": [(pd.Timestamp(default_issued) + pd.DateOffset(months=cert_months[c])).date()
                    for c in shop["certs"]],
    })
    edited = st.data_editor(
        cert_table,
        key=f"reg_cert_dates_{st.session_state.get('reg_version', 0)}",
        hide_index=True, width="stretch",
        disabled=["Certification"],
        column_order=["Certification", "Issued", "Expires"],
        column_config={
            "Issued": st.column_config.DateColumn("Issued", required=True),
            "Expires": st.column_config.DateColumn("Expires", required=True),
        },
    )
    for row in edited.itertuples():
        if pd.isna(row.Issued) or pd.isna(row.Expires):
            continue
        issued, expires = pd.Timestamp(row.Issued).date(), pd.Timestamp(row.Expires).date()
        if issued > expires:
            st.warning(f"{row.Certification}: the issue date is after the expiry date, so it doesn't count.")
        shop_certs[row.code] = (issued, expires)

result = evaluate(opps, reqs, set(shop["naics"]), set(shop["caps"]), shop_certs, as_of)
eligible = result[result["missing"] == 0].copy()
one_away = result[result["missing"] == 1].copy()

m1, m2, m3 = st.columns(3)
m1.metric("Contracts you can bid on", len(eligible))
m2.metric("One requirement away", len(one_away))
m3.metric("Open contracts checked", len(result))

st.subheader("Contracts you can bid on")
if eligible.empty:
    st.info(f"Your shop doesn't meet every requirement of any open contract on {as_of:%B %d, %Y}. "
            "See the contracts you're closest to below.")
else:
    eligible["score"] = eligible["industry_fit"] + eligible["headroom"]
    eligible = eligible.sort_values(["score", "title"], ascending=[False, True])
    st.dataframe(
        pd.DataFrame({
            "Contract": eligible["title"], "NAICS": eligible["naics_code"],
            "Responses due": due(eligible["response_deadline_utc"]),
            "ITAR": eligible["itar"].map({1: "Yes", 0: ""}),
            "Industry fit (of 40)": eligible["industry_fit"],
            "Cert headroom (of 20)": eligible["headroom"],
            "Score (of 60)": eligible["score"],
        }),
        hide_index=True, width="stretch",
    )
    st.caption("Industry fit: the contract's NAICS code is one of yours. Cert headroom: every required "
               f"certification stays valid at least {HEADROOM_DAYS} days after the eligibility date. "
               "Registered shops can also earn up to 40 points for their past win rate, but a new shop "
               "has no bid history, so those points don't apply here.")

st.subheader("One requirement away")
if one_away.empty:
    st.write("No open contract is exactly one requirement away for your shop.")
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
    st.write(f"Getting **{top.index[0]}** would unlock the most contracts: {int(top.iloc[0])}.")

st.caption("Shops, certifications, capabilities and requirements are mock data. "
           "Contract titles and NAICS codes are real (SAM.gov).")
