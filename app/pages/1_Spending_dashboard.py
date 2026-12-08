"""Spending dashboard: where DoD manufacturing money goes in New England (real data).

Built on queries 7.2 (small-business share), 7.4 (top-3 concentration) and
7.3 (suppliers above their industry's average award), FY2022-2026.
"""
from __future__ import annotations

import altair as alt
import mysql.connector
import pandas as pd
import streamlit as st

from db import run_query

st.set_page_config(page_title="Spending dashboard", layout="wide")

BLUE, ORANGE = "#2F6DB5", "#B4531A"

SHARE_SQL = """
SELECT ca.naics_code, n.title,
       SUM(t.obligation) AS total,
       SUM(CASE WHEN t.business_size = 'SMALL BUSINESS' THEN t.obligation ELSE 0 END) AS small
FROM award_transaction AS t
JOIN contract_award AS ca ON ca.award_key = t.award_key
JOIN naics_code AS n ON n.naics_code = ca.naics_code
WHERE t.fiscal_year BETWEEN 2022 AND 2026
GROUP BY ca.naics_code, n.title
ORDER BY total DESC
"""

CONCENTRATION_SQL = """
WITH recipient_totals AS (
    SELECT ca.naics_code, ca.recipient_uei, SUM(t.obligation) AS total
    FROM award_transaction AS t
    JOIN contract_award AS ca ON ca.award_key = t.award_key
    WHERE ca.recipient_uei IS NOT NULL
    GROUP BY ca.naics_code, ca.recipient_uei
    HAVING SUM(t.obligation) > 0
),
ranked AS (
    SELECT naics_code, recipient_uei, total,
           RANK() OVER (PARTITION BY naics_code ORDER BY total DESC) AS rnk,
           SUM(total) OVER (PARTITION BY naics_code) AS naics_total
    FROM recipient_totals
)
SELECT naics_code, COUNT(*) AS recipients,
       100 * SUM(CASE WHEN rnk <= 3 THEN total END) / MAX(naics_total) AS top3_share
FROM ranked
GROUP BY naics_code
"""

YEARLY_SQL = """
SELECT t.fiscal_year, SUM(t.obligation) AS total,
       SUM(CASE WHEN t.business_size = 'SMALL BUSINESS' THEN t.obligation ELSE 0 END) AS small
FROM award_transaction AS t
JOIN contract_award AS ca ON ca.award_key = t.award_key
WHERE ca.naics_code = %s AND t.fiscal_year BETWEEN 2022 AND 2026
GROUP BY t.fiscal_year
ORDER BY t.fiscal_year
"""

# Query 7.3 for one NAICS code: suppliers whose average award beats the code's average.
ABOVE_AVG_SQL = """
WITH award_totals AS (
    SELECT ca.award_key, ca.recipient_uei, ca.naics_code, SUM(t.obligation) AS award_total
    FROM contract_award AS ca
    JOIN award_transaction AS t ON t.award_key = ca.award_key
    WHERE t.fiscal_year BETWEEN 2022 AND 2026 AND ca.naics_code = %s
    GROUP BY ca.award_key, ca.recipient_uei, ca.naics_code
),
naics_avg AS (
    SELECT AVG(award_total) AS avg_award FROM award_totals
)
SELECT c.company_name AS Supplier, c.state_code AS State, COUNT(*) AS Awards,
       ROUND(AVG(a.award_total), 0) AS avg_award,
       ROUND((SELECT avg_award FROM naics_avg), 0) AS naics_avg
FROM award_totals AS a
JOIN company AS c ON c.uei = a.recipient_uei
GROUP BY a.recipient_uei, c.company_name, c.state_code
HAVING AVG(a.award_total) > (SELECT avg_award FROM naics_avg)
ORDER BY avg_award DESC
LIMIT 10
"""


@st.cache_data(ttl=3600)
def load(sql: str, params: tuple = ()):
    df = run_query(sql, params)
    for col in df.columns:   # MySQL returns DECIMAL; convert so charts and math work
        if df[col].dtype == object and len(df) and hasattr(df[col].iloc[0], "as_integer_ratio"):
            df[col] = df[col].astype(float)
    return df


def money(x: float) -> str:
    if abs(x) >= 1e9:
        return f"${x / 1e9:,.1f}B"
    if abs(x) >= 1e6:
        return f"${x / 1e6:,.1f}M"
    return f"${x / 1e3:,.0f}K"


st.title("Spending dashboard")
st.write("Where Department of Defense manufacturing money went in New England, FY2022–2026, "
         "across our 5 industry codes. All figures are real USAspending.gov data.")

try:
    share = load(SHARE_SQL)
    conc = load(CONCENTRATION_SQL)
except mysql.connector.Error as err:
    st.error(f"Can't reach the database: {err}. Check the DB_ settings in .env.")
    st.stop()

share["pct"] = 100 * share["small"] / share["total"]
share = share.merge(conc, on="naics_code")
share["label"] = share["title"] + " (" + share["naics_code"] + ")"

total, small = share["total"].sum(), share["small"].sum()
m1, m2, m3 = st.columns(3)
m1.metric("Total DoD spending", money(total))
m2.metric("Share to small businesses", f"{100 * small / total:.1f}%")
m3.metric("Codes where the top 3 take over half", f"{int((share['top3_share'] > 50).sum())} of 5")

# Small-business share by industry (query 7.2)
st.subheader("Small businesses win machine-shop work, but almost none of the money")
share["group"] = share["pct"].apply(lambda p: "Under 10%" if p < 10 else "10% or more")
bars = alt.Chart(share).mark_bar().encode(
    x=alt.X("pct:Q", title="Small-business share of spending (%)", scale=alt.Scale(domain=[0, 100])),
        y=alt.Y("label:N", sort=alt.EncodingSortField(field="pct", order="descending"), title=None,
            axis=alt.Axis(labelLimit=400)),
    color=alt.Color("group:N", scale=alt.Scale(domain=["10% or more", "Under 10%"], range=[BLUE, ORANGE]),
                    legend=None),
    tooltip=[alt.Tooltip("label:N", title="Industry"), alt.Tooltip("pct:Q", title="Small business %", format=".1f")],
)
labels = bars.mark_text(align="left", dx=6, color="#1B2A41").encode(text=alt.Text("pct:Q", format=".1f"))
st.altair_chart((bars + labels).properties(height=260))

st.dataframe(
    pd.DataFrame({
        "Industry": share["label"], "Total": share["total"].map(money),
        "Small business": share["small"].map(money), "Small business %": share["pct"].round(1),
    }),
    hide_index=True, width="stretch",
)

# Concentration (query 7.4)
st.subheader("A few contractors take most of the money")
conc_chart = alt.Chart(share).mark_bar(color=BLUE).encode(
    x=alt.X("top3_share:Q", title="Share of spending going to the top 3 contractors (%)",
            scale=alt.Scale(domain=[0, 100])),
    y=alt.Y("label:N", sort="-x", title=None),
    tooltip=[alt.Tooltip("label:N", title="Industry"), alt.Tooltip("top3_share:Q", format=".1f"),
             alt.Tooltip("recipients:Q", title="Recipients")],
)
half = alt.Chart(pd.DataFrame({"x": [50]})).mark_rule(color=ORANGE, strokeDash=[6, 4]).encode(x="x:Q")
conc_labels = conc_chart.mark_text(align="left", dx=6, color="#1B2A41").encode(
    text=alt.Text("top3_share:Q", format=".1f"))
st.altair_chart((conc_chart + conc_labels + half).properties(height=260))
st.caption("Dashed line: half of all spending. In every one of our 5 codes, the top 3 contractors take more.")

# One industry in detail
st.divider()
st.subheader("Look at one industry")
pick = st.selectbox("Industry", range(len(share)), format_func=lambda i: share["label"].iloc[i])
row = share.iloc[pick]
code = row["naics_code"]

d1, d2, d3 = st.columns(3)
d1.metric("Total spending", money(row["total"]))
d2.metric("Small-business share", f"{row['pct']:.1f}%")
d3.metric("Top-3 contractor share", f"{row['top3_share']:.1f}%")

yearly = load(YEARLY_SQL, (code,))
yearly["Other than small"] = yearly["total"] - yearly["small"]
yearly = yearly.rename(columns={"small": "Small business", "fiscal_year": "Fiscal year"})
long = yearly.melt(id_vars="Fiscal year", value_vars=["Small business", "Other than small"],
                   var_name="Business size", value_name="Obligations")
st.altair_chart(
    alt.Chart(long).mark_bar().encode(
        x=alt.X("Fiscal year:O"),
        y=alt.Y("Obligations:Q", title="Net obligations ($)"),
        color=alt.Color("Business size:N", scale=alt.Scale(domain=["Small business", "Other than small"],
                                                           range=[ORANGE, BLUE])),
        tooltip=["Fiscal year:O", "Business size:N", alt.Tooltip("Obligations:Q", format="$,.0f")],
    ).properties(height=280)
)

above = load(ABOVE_AVG_SQL, (code,))
st.write("**Suppliers whose average award is above this industry's average** (query 7.3, top 10)")
if above.empty:
    st.write("No supplier is above the average in this industry.")
else:
    st.write(f"Industry average award: {money(above['naics_avg'].iloc[0])}")
    st.dataframe(
        pd.DataFrame({
            "Supplier": above["Supplier"], "State": above["State"], "Awards": above["Awards"],
            "Average award": above["avg_award"].map(money),
            "Times the industry average": (above["avg_award"] / above["naics_avg"]).round(1),
        }),
        hide_index=True, width="stretch",
    )

st.caption("Source: USAspending.gov, DoD obligations to New England recipients, FY2022–2026. "
           "Net of deobligations. Business size is the contracting officer's determination.")