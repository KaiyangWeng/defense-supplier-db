"""Clean the SAM.gov downloads into data/processed/opportunity.csv (issue #10).

Input:  data/raw/sam/opportunities_<naics>.json   (from etl/download_sam.py)
Output: data/processed/opportunity.csv

One row per notice (noticeId). Columns:
    notice_id, solicitation_number, title, notice_type, base_type,
    is_biddable        1 for Solicitation / Combined Synopsis/Solicitation; 0 for
                       Sources Sought, Presolicitation, Award Notice, etc.
    is_open            1 if active and the response deadline is after the run time
    naics_code, other_naics_codes, psc_code,
    agency_code        2nd part of fullParentPathCode, e.g. 1700 = Navy. Same codes
                       as our agency table (from USAspending).
    agency_name, office_code, office_name,
    set_aside_code, set_aside_description,
    posted_date, response_deadline_utc, archive_date,
    pop_city, pop_state, pop_zip       place of performance (often blank)
    ui_link, data_source = REAL

Cleaning rules (also logged in docs/DATA_CLEANING.md):
  - Keep Department of Defense notices only.
  - The same notice can come back under more than one NAICS query; keep it once.
  - Point-of-contact names, emails and phones are NOT stored (not needed; personal data).
  - Response deadlines come with different UTC offsets; they are converted to UTC.
  - The public API has no field for required certifications (AS9100, ITAR, CMMC).
    That is reported in issue #10; requirements will be mock data.

Usage (from the repo root):
    python etl/clean_sam.py
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw/sam")
PROCESSED = Path("data/processed")
OUT_FILE = PROCESSED / "opportunity.csv"
BIDDABLE_TYPES = {"Solicitation", "Combined Synopsis/Solicitation"}


def nested(record: dict, *keys):
    value = record
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def blank_to_none(value):
    if value is None:
        return None
    text = str(value).strip()
    return None if text in {"", "null", "None"} else text


def flatten(record: dict) -> dict:
    naics_list = [c for c in (record.get("naicsCodes") or []) if c]
    primary = blank_to_none(record.get("naicsCode")) or (naics_list[0] if naics_list else None)
    path_code = record.get("fullParentPathCode") or ""
    path_name = record.get("fullParentPathName") or ""
    code_parts = path_code.split(".") if path_code else []
    name_parts = path_name.split(".") if path_name else []
    return {
        "notice_id": blank_to_none(record.get("noticeId")),
        "solicitation_number": blank_to_none(record.get("solicitationNumber")),
        "title": blank_to_none(record.get("title")),
        "notice_type": blank_to_none(record.get("type")),
        "base_type": blank_to_none(record.get("baseType")),
        "active": blank_to_none(record.get("active")),
        "naics_code": primary,
        "other_naics_codes": ";".join(c for c in naics_list if c != primary) or None,
        "psc_code": (blank_to_none(record.get("classificationCode")) or "").upper() or None,
        "department_name": name_parts[0].strip() if name_parts else None,
        "agency_code": code_parts[1].strip() if len(code_parts) > 1 else None,
        "agency_name": name_parts[1].strip() if len(name_parts) > 1 else None,
        "office_code": code_parts[-1].strip() if len(code_parts) > 2 else None,
        "office_name": name_parts[-1].strip() if len(name_parts) > 2 else None,
        "set_aside_code": blank_to_none(record.get("typeOfSetAside")),
        "set_aside_description": blank_to_none(record.get("typeOfSetAsideDescription")),
        "posted_date": blank_to_none(record.get("postedDate")),
        "response_deadline_raw": blank_to_none(record.get("responseDeadLine")),
        "archive_date": blank_to_none(record.get("archiveDate")),
        "office_state": blank_to_none(nested(record, "officeAddress", "state")),
        "office_zip": blank_to_none(nested(record, "officeAddress", "zipcode")),
        "pop_city": blank_to_none(nested(record, "placeOfPerformance", "city", "name")),
        "pop_state": blank_to_none(nested(record, "placeOfPerformance", "state", "code")),
        "pop_zip": blank_to_none(nested(record, "placeOfPerformance", "zip")),
        "ui_link": blank_to_none(record.get("uiLink")),
    }


def load_raw() -> tuple[pd.DataFrame, list[str]]:
    files = sorted(RAW_DIR.glob("opportunities_*.json"))
    if not files:
        raise SystemExit(f"No files in {RAW_DIR}. Run etl/download_sam.py first.")
    rows, notes = [], []
    for path in files:
        payload = json.loads(path.read_text())
        records = payload.get("records", [])
        notes.append(f"{path.name}: {len(records):,} records (API total {payload.get('total_records')}), "
                     f"retrieved {payload.get('retrieved_at')}")
        rows.extend(flatten(r) for r in records)
    return pd.DataFrame(rows), notes


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def main() -> None:
    section("Reading raw SAM.gov files")
    df, notes = load_raw()
    for line in notes:
        print("  " + line)
    print(f"  {len(df):,} rows in total")

    section("Cleaning")
    no_id = df["notice_id"].isna()
    print(f"  rows without a notice_id dropped: {no_id.sum():,}")
    df = df[~no_id]

    dupes = df["notice_id"].duplicated()
    print(f"  same notice returned under more than one NAICS query, kept once: {dupes.sum():,}")
    df = df.drop_duplicates("notice_id").copy()

    print("  departments in the data:")
    for name, n in df["department_name"].value_counts(dropna=False).items():
        print(f"    {name}: {n:,}")
    is_dod = df["department_name"].fillna("").str.upper().eq("DEPT OF DEFENSE")
    print(f"  non-DoD notices dropped: {(~is_dod).sum():,}")
    df = df[is_dod].copy()

    df["posted_date"] = pd.to_datetime(df["posted_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    df["archive_date"] = pd.to_datetime(df["archive_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    deadline = pd.to_datetime(df["response_deadline_raw"], errors="coerce", utc=True, format="mixed")
    bad = df["response_deadline_raw"].notna() & deadline.isna()
    if bad.any():
        print(f"  WARNING: {bad.sum():,} response deadlines could not be read, set to NULL")
    df["response_deadline_utc"] = deadline.dt.strftime("%Y-%m-%d %H:%M:%S")

    now = pd.Timestamp(datetime.now(timezone.utc))
    df["is_biddable"] = df["notice_type"].isin(BIDDABLE_TYPES).astype(int)
    df["is_open"] = ((df["active"] == "Yes") & (deadline > now)).astype(int)

    no_set_aside = df["set_aside_description"].fillna("").str.lower().str.startswith("no set aside") | \
        df["set_aside_code"].fillna("").str.upper().isin(["", "NONE"])
    df["has_set_aside"] = (~no_set_aside).astype(int)

    multi = df["other_naics_codes"].notna()
    print(f"  notices listing more than one NAICS code: {multi.sum():,} (first code kept as naics_code)")

    section("What we got (DoD only)")
    print(f"  {len(df):,} DoD notices")
    print("\n  by notice type:")
    print(df["notice_type"].value_counts(dropna=False).to_string())
    print("\n  by NAICS:")
    print(df["naics_code"].value_counts(dropna=False).to_string())
    print("\n  by agency:")
    print(df.groupby(["agency_code", "agency_name"], dropna=False).size().sort_values(ascending=False).to_string())
    print(f"\n  biddable (solicitation types): {df['is_biddable'].sum():,}")
    print(f"  biddable AND still open now: {(df['is_biddable'] & df['is_open']).sum():,}")
    print(f"  with a real set-aside (not 'No Set aside used'): {df['has_set_aside'].sum():,}")
    print(df["set_aside_description"].value_counts().head(10).to_string())
    print(f"\n  with a place-of-performance state: {df['pop_state'].notna().sum():,}")
    print(f"  with a contracting-office state: {df['office_state'].notna().sum():,}")
    print(df["office_state"].value_counts().head(8).to_string())
    ne = df["pop_state"].isin(["MA", "CT", "RI", "NH", "VT", "ME"])
    print(f"  place of performance in New England: {ne.sum():,} (Massachusetts: {(df['pop_state'] == 'MA').sum():,})")

    section("Links to our other cleaned tables")
    for table, key, column in [("agency", "agency_code", "agency_code"),
                               ("psc", "psc_code", "psc_code"),
                               ("contracting_office", "office_code", "office_code")]:
        path = PROCESSED / f"{table}.csv"
        if not path.exists():
            print(f"  {table}.csv not found, skipped")
            continue
        known = set(pd.read_csv(path, dtype=str)[key].dropna())
        values = df[column].dropna()
        missing = ~values.isin(known)
        print(f"  opportunity.{column} -> {table}: {missing.sum():,} of {len(values):,} not in {table}.csv")
        if column == "psc_code":
            short = values.str.len() < 4
            print(f"    PSC values shorter than 4 characters (product group only, not a full PSC): {short.sum():,}")
        if missing.any():
            print(f"    e.g. {sorted(values[missing].unique())[:8]}")

    section("Fields the public API does not have")
    print("  No field for required certifications (AS9100, ITAR, CMMC) or shop capabilities.")
    print("  -> opportunity_requirement must be mock data (report this in issue #10).")

    columns = ["notice_id", "solicitation_number", "title", "notice_type", "base_type", "is_biddable", "is_open",
               "naics_code", "other_naics_codes", "psc_code", "agency_code", "agency_name",
               "office_code", "office_name", "office_state", "office_zip", "has_set_aside", "set_aside_code", "set_aside_description",
               "posted_date", "response_deadline_utc", "archive_date",
               "pop_city", "pop_state", "pop_zip", "ui_link"]
    out = df[columns].copy()
    out["data_source"] = "REAL"
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_FILE, index=False)
    print(f"\nSaved {len(out):,} rows -> {OUT_FILE}")


if __name__ == "__main__":
    main()
