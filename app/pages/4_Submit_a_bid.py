"""Submit a bid: insert a bid and let the database's ITAR trigger accept or reject it.

The trigger trg_enforce_itar_compliance (sql/procedures.sql) runs BEFORE INSERT
on bid. In test mode the insert is rolled back, so demos never change the data.
"""
from __future__ import annotations

from datetime import date

import mysql.connector
import streamlit as st

from db import get_connection, run_query

st.set_page_config(page_title="Submit a bid", layout="wide")

AS_OF_DEFAULT = date(2026, 11, 21)
DEMO_NOTICE = "29c6ec2028234821abc9492aab9caa1f"   # ITAR-controlled contract used in the queries PDF
DEMO_REJECTED = "MOCK00000002"                     # no ITAR registration: rejected
DEMO_ACCEPTED = "MOCK00000001"                     # valid ITAR registration: accepted

SHOPS_SQL = """
SELECT uei, company_name, city FROM company
WHERE state_code = 'MA' AND data_source = 'MOCK' ORDER BY company_name
"""

OPPS_SQL = """
SELECT o.notice_id, o.title, o.naics_code, COALESCE(i.is_itar_controlled, 0) AS itar
FROM opportunity AS o
LEFT JOIN opportunity_itar AS i ON i.notice_id = o.notice_id
WHERE o.is_open = 1
  AND (EXISTS (SELECT 1 FROM opportunity_cert_requirement AS r WHERE r.notice_id = o.notice_id)
       OR EXISTS (SELECT 1 FROM opportunity_capability_requirement AS r WHERE r.notice_id = o.notice_id))
ORDER BY itar DESC, o.title
"""

ITAR_REG_SQL = """
SELECT issued_date, expires_date FROM company_certification
WHERE uei = %s AND certification_code = 'ITAR_REG'
"""

MISSING_SQL = """
SELECT c.certification_name AS item FROM opportunity_cert_requirement AS r
JOIN certification AS c ON c.certification_code = r.certification_code
WHERE r.notice_id = %s AND NOT EXISTS (
    SELECT 1 FROM company_certification AS cc
    WHERE cc.uei = %s AND cc.certification_code = r.certification_code
      AND cc.issued_date <= %s AND cc.expires_date >= %s)
UNION ALL
SELECT cap.capability_name FROM opportunity_capability_requirement AS r
JOIN capability AS cap ON cap.capability_code = r.capability_code
WHERE r.notice_id = %s AND NOT EXISTS (
    SELECT 1 FROM company_capability AS cp
    WHERE cp.uei = %s AND cp.capability_code = r.capability_code)
"""

INSERT_SQL = """
INSERT INTO bid (notice_id, uei, bid_date, bid_amount, outcome, data_source)
VALUES (%s, %s, %s, %s, 'pending', 'MOCK')
"""


@st.cache_data(ttl=600)
def load(sql: str, params: tuple = ()):
    return run_query(sql, params)


def submit_bid(notice_id: str, uei: str, bid_date: date, amount: float, test_only: bool) -> tuple[bool, str]:
    """Insert one bid. Returns (accepted, message). Test mode rolls the insert back."""
    conn = get_connection()
    try:
        conn.start_transaction()
        cur = conn.cursor()
        cur.execute(INSERT_SQL, (notice_id, uei, bid_date, amount))
        new_id = cur.lastrowid
        if test_only:
            conn.rollback()
            return True, "The database accepted this bid. Test mode: it was rolled back, nothing was saved."
        conn.commit()
        return True, f"The database accepted this bid and saved it as bid {new_id}."
    except mysql.connector.Error as err:
        conn.rollback()
        if err.errno == 1644:   # SIGNAL SQLSTATE '45000' from the trigger
            return False, f"The database rejected this bid: {err.msg}"
        return False, f"The bid couldn't be saved: {err}"
    finally:
        conn.close()


def use_demo(uei: str) -> None:
    st.session_state["shop"] = uei
    st.session_state["contract"] = DEMO_NOTICE
    st.session_state["bid_date"] = AS_OF_DEFAULT


st.title("Submit a bid")
st.write("Place a bid for a shop. Before saving it, the database checks the ITAR rule: a bid on an "
         "ITAR-controlled contract is refused unless the shop's ITAR registration is valid on the bid date.")

try:
    shops = load(SHOPS_SQL)
    opps = load(OPPS_SQL)
except mysql.connector.Error as err:
    st.error(f"Can't reach the database: {err}. Check the DB_ settings in .env.")
    st.stop()

shop_name = dict(zip(shops["uei"], shops["company_name"] + " (" + shops["city"].str.title() + ")"))
opp_label = {r.notice_id: f"{r.title} ({r.naics_code}){'  [ITAR]' if int(r.itar) else ''}"
             for r in opps.itertuples()}
opp_itar = {r.notice_id: int(r.itar) for r in opps.itertuples()}

st.write("**Try the trigger demo**")
b1, b2 = st.columns(2)
b1.button("Shop without ITAR registration", on_click=use_demo, args=(DEMO_REJECTED,),
          help="Fills in the form with the rejected case from the queries PDF.")
b2.button("Shop with valid ITAR registration", on_click=use_demo, args=(DEMO_ACCEPTED,),
          help="Fills in the form with the accepted case from the queries PDF.")

st.session_state.setdefault("shop", DEMO_REJECTED)
st.session_state.setdefault("contract", DEMO_NOTICE)
st.session_state.setdefault("bid_date", AS_OF_DEFAULT)

c1, c2 = st.columns(2)
uei = c1.selectbox("Shop", list(shop_name), format_func=shop_name.get, key="shop")
notice_id = c2.selectbox("Open contract", list(opp_label), format_func=opp_label.get, key="contract")
c3, c4 = st.columns(2)
bid_date = c3.date_input("Bid date", key="bid_date")
amount = c4.number_input("Bid amount ($)", min_value=1.0, value=150000.0, step=1000.0)

# What the shop looks like for this contract, before submitting
missing = load(MISSING_SQL, (notice_id, uei, bid_date, bid_date, notice_id, uei))
if opp_itar[notice_id]:
    reg = load(ITAR_REG_SQL, (uei,))
    if reg.empty:
        st.warning("ITAR-controlled contract. This shop has no ITAR registration on file.")
    else:
        issued, expires = reg["issued_date"].iloc[0], reg["expires_date"].iloc[0]
        valid = issued <= bid_date <= expires
        msg = f"ITAR-controlled contract. This shop's ITAR registration runs {issued:%b %d, %Y} to {expires:%b %d, %Y}"
        (st.success if valid else st.warning)(msg + (", valid on the bid date." if valid else ", not valid on the bid date."))
if missing.empty:
    st.write("This shop meets every requirement of this contract on the bid date.")
else:
    st.write(f"This shop is missing {len(missing)} requirement{'s' if len(missing) != 1 else ''}: "
             f"{', '.join(missing['item'])}. The database still accepts the bid unless the ITAR rule blocks it.")

test_only = st.toggle("Test only: undo the bid after the check", value=True,
                      help="On: the bid is inserted and then rolled back. Off: the bid is saved to the database.")

if st.button("Submit bid", type="primary"):
    accepted, message = submit_bid(notice_id, uei, bid_date, amount, test_only)
    (st.success if accepted else st.error)(message)
    if accepted and not test_only:
        st.cache_data.clear()

with st.expander("How the database enforces this"):
    st.code(
        "trg_enforce_itar_compliance  (BEFORE INSERT ON bid)\n"
        "If the contract is ITAR-controlled and the shop has no ITAR registration\n"
        "with issued_date <= bid_date <= expires_date, the insert is refused with\n"
        "SIGNAL SQLSTATE '45000' (MySQL error 1644).",
        language=None,
    )

st.caption("Shops, certifications, requirements and bids are mock data. "
           "Contract titles and NAICS codes are real (SAM.gov).")