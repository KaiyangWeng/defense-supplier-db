"""AI usage: shows docs/AI_USAGE.md, the course-required log of how we used AI.

The file is read live, so this page always matches it. Parsing is cached on the
file's modification time, so an edit to the file shows up on the next rerun.
"""
from __future__ import annotations

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from db import REPO_ROOT

st.set_page_config(page_title="AI usage", layout="wide")

LOG_PATH: Path = REPO_ROOT / "docs" / "AI_USAGE.md"
BLUE = "#2F6DB5"


def split_row(line: str) -> list[str]:
    """Split one Markdown table row into cells; an escaped \\| stays inside its cell."""
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    cells = body.replace("\\|", "\0").split("|")
    return [c.replace("\0", "|").strip() for c in cells]


def is_separator(cells: list[str]) -> bool:
    """True for the |---|---| row under the header."""
    return all(c and set(c) <= set("-: ") for c in cells)


def parse_log(text: str) -> tuple[str, pd.DataFrame]:
    """Return (intro Markdown above the table, table rows as a DataFrame)."""
    lines = text.splitlines()
    first = next((i for i, line in enumerate(lines) if line.lstrip().startswith("|")), len(lines))
    intro = "\n".join(lines[:first]).strip()
    header: list[str] | None = None
    rows: list[list[str]] = []
    for line in lines[first:]:
        if not line.lstrip().startswith("|"):
            break   # the table ends at the first non-table line
        cells = split_row(line)
        if header is None:
            header = cells
        elif is_separator(cells):
            continue
        elif len(cells) == len(header):
            rows.append(cells)
    return intro, pd.DataFrame(rows, columns=header or [])


@st.cache_data
def load_log(path: str, mtime: float) -> tuple[str, pd.DataFrame]:
    # mtime is only part of the cache key: a changed file gets a new cache entry.
    return parse_log(Path(path).read_text(encoding="utf-8"))


st.title("AI usage")

if not LOG_PATH.is_file():
    st.error(f"Can't find the AI usage log at {LOG_PATH}. It should be docs/AI_USAGE.md in the repo.")
    st.stop()

intro, log = load_log(str(LOG_PATH), LOG_PATH.stat().st_mtime)
if log.empty or len(log.columns) < 6:
    st.error("The AI usage log has no table in the expected 6-column format.")
    st.stop()

date_col, member_col, task_col = log.columns[:3]
detail_cols = list(log.columns[3:])

st.markdown(intro)

dates = log[date_col].str[:10]   # "2026-11-24/25" sorts by its first day
m1, m2, m3 = st.columns(3)
m1.metric("Logged tasks", len(log))
m2.metric("Team members with entries", log[member_col].nunique())
m3.metric("Date range", f"{dates.min()} to {dates.max()}")

counts = log[member_col].value_counts().rename_axis("member").reset_index(name="entries")
st.subheader("Entries per team member")
st.altair_chart(
    alt.Chart(counts).mark_bar(color=BLUE).encode(
        x=alt.X("entries:Q", title="Entries", axis=alt.Axis(tickMinStep=1)),
        y=alt.Y("member:N", sort="-x", title=None),
        tooltip=[alt.Tooltip("member:N", title="Team member"), alt.Tooltip("entries:Q", title="Entries")],
    ).properties(height=40 * len(counts) + 20)
)

st.subheader("Entries")
f1, f2 = st.columns([1, 2])
members = f1.multiselect("Team member", sorted(log[member_col].unique()))
search = f2.text_input("Search", max_chars=100, placeholder="Search every column").strip()

shown = log
if members:
    shown = shown[shown[member_col].isin(members)]
if search:
    needle = search.lower()
    shown = shown[shown.apply(lambda row: any(needle in str(v).lower() for v in row), axis=1)]

st.write(f"Showing {len(shown)} of {len(log)} entries.")
for row in shown.itertuples(index=False):
    values = dict(zip(log.columns, row))
    with st.expander(f"{values[date_col]}: {values[member_col]}, {values[task_col]}"):
        for col in detail_cols:
            st.markdown(f"**{col}**")
            st.markdown(values[col])

st.caption("Source: docs/AI_USAGE.md in the project repository, read when this page loads.")
