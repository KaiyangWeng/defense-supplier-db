"""Clean the SAM.gov downloads (issue #10).

Part 1, opportunities
  Input:  data/raw/sam/opportunities_<naics>.json   (from etl/download_sam.py)
  Output: data/processed/opportunity.csv

Part 2, entities (runs only if the entity extract has been downloaded)
  Input:  data/raw/sam/entities_new_england.json(.gz/.zip)
  Output: data/processed/company_sam.csv     SAM registration details, one row per UEI
          data/processed/company_naics.csv   every NAICS code each company registered,
                                             with SBA small-business status per code
  Only companies already in data/processed/company.csv are kept. The rest of the
  New England file is not stored: we only need our companies, and SAM.gov's terms
  limit sharing D&B-sourced data in bulk.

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

import gzip
import json
import zipfile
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


def clean_opportunities() -> None:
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



# ---------------------------------------------------------------- entities

def find_entity_file() -> Path | None:
    for name in ["entities_new_england.json", "entities_new_england.json.gz", "entities_new_england.zip"]:
        path = RAW_DIR / name
        if path.exists():
            return path
    return None


def read_entity_file(path: Path):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            inner = [n for n in z.namelist() if not n.endswith("/")][0]
            return json.loads(z.read(inner))
    if path.suffix == ".gz":
        with gzip.open(path) as f:
            return json.load(f)
    return json.loads(path.read_text())


def entity_records(payload) -> list[dict]:
    """The extract is a list of entities, possibly wrapped in an object; find that list."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for value in payload.values():
            if isinstance(value, list) and value and isinstance(value[0], dict) and "entityRegistration" in value[0]:
                return value
    raise SystemExit("Could not find the list of entities in the extract file. Show the file's first lines to check its layout.")


def join_list(items, key) -> str | None:
    values = [str(i.get(key)).strip() for i in (items or []) if isinstance(i, dict) and i.get(key)]
    return "; ".join(dict.fromkeys(values)) or None


def clean_entities() -> None:
    path = find_entity_file()
    if path is None:
        section("Entities")
        print("  No entity extract downloaded yet; skipped.")
        print("  Run: python etl/download_sam.py --entities request   (then --entities fetch)")
        return
    company_path = PROCESSED / "company.csv"
    if not company_path.exists():
        raise SystemExit("data/processed/company.csv is missing. Run etl/clean_usaspending.py first.")
    our_ueis = set(pd.read_csv(company_path, dtype=str)["uei"].dropna().str.upper())

    section("Entities: reading the New England extract")
    records = entity_records(read_entity_file(path))
    print(f"  {path.name}: {len(records):,} registered entities in New England")

    companies, naics_rows = [], []
    for r in records:
        reg = r.get("entityRegistration") or {}
        uei = (reg.get("ueiSAM") or "").strip().upper()
        if uei not in our_ueis:
            continue
        core = r.get("coreData") or {}
        general = core.get("generalInformation") or {}
        address = core.get("physicalAddress") or {}
        types = core.get("businessTypes") or {}
        goods = (r.get("assertions") or {}).get("goodsAndServices") or {}
        primary = blank_to_none(goods.get("primaryNaics"))
        naics_list = goods.get("naicsList") or []
        primary_small = next((n.get("sbaSmallBusiness") for n in naics_list
                              if isinstance(n, dict) and n.get("naicsCode") == primary), None)
        companies.append({
            "uei": uei,
            "sam_cage_code": blank_to_none(reg.get("cageCode")),
            "sam_legal_name": blank_to_none(reg.get("legalBusinessName")),
            "registration_status": blank_to_none(reg.get("registrationStatus")),
            "registration_expiration_date": blank_to_none(reg.get("registrationExpirationDate")),
            "sam_state": blank_to_none(address.get("stateOrProvinceCode")),
            "sam_city": blank_to_none(address.get("city")),
            "entity_structure": blank_to_none(general.get("entityStructureDesc") or general.get("entityStructureDescription")),
            "organization_structure": blank_to_none(general.get("organizationStructureDesc")),
            "primary_naics": primary,
            "small_for_primary_naics": blank_to_none(primary_small),
            "business_types": join_list(types.get("businessTypeList"), "businessTypeDescription"),
            "sba_business_types": join_list(types.get("sbaBusinessTypeList"), "sbaBusinessTypeDesc"),
            "evs_source": blank_to_none(reg.get("evsSource")),
            "dnb_open_data": blank_to_none(reg.get("dnbOpenData")),
        })
        for n in naics_list:
            if isinstance(n, dict) and n.get("naicsCode"):
                naics_rows.append({
                    "uei": uei,
                    "naics_code": str(n["naicsCode"]).strip(),
                    "is_primary": int(str(n["naicsCode"]).strip() == primary),
                    "sba_small_business": blank_to_none(n.get("sbaSmallBusiness")),
                })
    del records

    company_sam = pd.DataFrame(companies).drop_duplicates("uei")
    if len(company_sam):
        types_text = (company_sam["business_types"].fillna("") + ";" + company_sam["organization_structure"].fillna("")).str.lower()
        company_sam["is_manufacturer"] = types_text.str.contains("manufacturer of goods").astype(int)
    company_naics = pd.DataFrame(naics_rows, columns=["uei", "naics_code", "is_primary", "sba_small_business"])
    company_naics = company_naics.drop_duplicates(["uei", "naics_code"])

    section("Entities: what we found for our companies")
    company_table = pd.read_csv(company_path, dtype=str)
    ne_company = company_table[company_table["state_code"].isin(["MA", "CT", "RI", "NH", "VT", "ME"])]
    found = ne_company["uei"].str.upper().isin(set(company_sam["uei"]))
    print(f"  our New England companies: {len(ne_company):,}; found in the SAM extract: {found.sum():,}")
    print("  (not found = registration expired or never completed, or the company moved out of New England)")
    if len(company_sam):
        print("\n  registration status:")
        print(company_sam["registration_status"].value_counts(dropna=False).to_string())
        print("\n  small business for its own primary NAICS:")
        print(company_sam["small_for_primary_naics"].value_counts(dropna=False).to_string())
        print("\n  manufacturer of goods (from SAM business types):")
        print(company_sam["is_manufacturer"].map({1: "yes", 0: "no"}).value_counts().to_string())
        print("  (organization_structure mixes in legal forms such as 'Subchapter S Corporation', so it is not used for this)")

        print("\n  vendors that looked odd under manufacturing codes (docs/DATA_CLEANING.md):")
        names = company_table.set_index(company_table["uei"].str.upper())["company_name"]
        check = company_sam.assign(name=company_sam["uei"].map(names))
        for pattern in ["CLEAN HARBORS", "ATRENNE", "NOBLE SUPPLY", "RTX"]:
            hits = check[check["name"].fillna("").str.upper().str.contains(pattern, regex=False)]
            if hits.empty:
                print(f"    {pattern}: not found in the SAM extract")
            for _, row in hits.iterrows():
                print(f"    {row['name']}: manufacturer={'yes' if row['is_manufacturer'] else 'no'}, "
                      f"primary NAICS={row['primary_naics']}, small for it={row['small_for_primary_naics']}")
        ours = company_naics["naics_code"].isin(["332710", "332721", "332722", "336412", "336413"])
        print(f"\n  companies that registered at least one of our 5 NAICS codes: {company_naics.loc[ours, 'uei'].nunique():,}")
        dnb = company_sam["evs_source"].fillna("").str.upper().str.contains("D&B|DNB")
        print(f"  records sourced from D&B (must credit D&B if shown): {dnb.sum():,}")

    naics_path = PROCESSED / "naics_code.csv"
    if naics_path.exists() and len(company_naics):
        known = set(pd.read_csv(naics_path, dtype=str)["naics_code"])
        missing = ~company_naics["naics_code"].isin(known)
        print(f"  company_naics rows whose code is not in naics_code.csv (dropped, would break the FK): "
              f"{missing.sum():,} of {len(company_naics):,} -> {sorted(company_naics.loc[missing, 'naics_code'].unique())}")
        company_naics = company_naics[~missing]

    company_sam["data_source"] = "REAL"
    company_naics["data_source"] = "REAL"
    company_sam.to_csv(PROCESSED / "company_sam.csv", index=False)
    company_naics.to_csv(PROCESSED / "company_naics.csv", index=False)
    print(f"\nSaved {len(company_sam):,} rows -> data/processed/company_sam.csv")
    print(f"Saved {len(company_naics):,} rows -> data/processed/company_naics.csv")


def main() -> None:
    clean_opportunities()
    clean_entities()


if __name__ == "__main__":
    main()
