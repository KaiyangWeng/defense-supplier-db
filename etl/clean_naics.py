"""Clean the Census 2022 NAICS reference files into naics_code.csv (issue #11).

Input (downloaded from the data-2026-11-18 release into data/raw/):
    naics_2022_codes_2_6_digit.xlsx   every code (2- to 6-digit) with its title
    naics_2022_descriptions.xlsx      the official definition text for each code

Output:
    data/processed/naics_code.csv
        naics_code     e.g. 332710, 3327, 332, 31-33
        title          official title, whitespace cleaned
        level          number of digits: 2 (sector), 3, 4, 5, 6
        parent_code    the code one level up (332710 -> 33271 -> 3327 -> 332 -> 31-33)
        description    official definition text (can be long)
        in_scope       1 for our 5 project codes, else 0
        data_source    REAL

Cleaning steps (also logged in docs/DATA_CLEANING.md):
  - The header row is found by searching for a cell containing "Code", because the
    Census files have had blank rows and odd spacing in the header across years.
  - Codes are read as text so nothing turns into a float like 332710.0.
  - Sector codes can be ranges (31-33, 44-45, 48-49). A 3-digit code's parent is
    the sector whose range contains its first 2 digits.
  - Titles: collapse repeated spaces; drop a trailing superscript "T" marker
    (e.g. "Machine ShopsT") that some Census files use.

Usage (from the repo root):
    python etl/clean_naics.py
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
CODES_FILE = RAW_DIR / "naics_2022_codes_2_6_digit.xlsx"
DESCRIPTIONS_FILE = RAW_DIR / "naics_2022_descriptions.xlsx"
OUT_FILE = Path("data/processed/naics_code.csv")

IN_SCOPE = {"332710", "332721", "332722", "336412", "336413"}


def read_with_detected_header(path: Path) -> pd.DataFrame:
    """Read the first sheet, using the first row that has a cell containing 'Code' as the header."""
    raw = pd.read_excel(path, header=None, dtype=str)
    for i in range(min(10, len(raw))):
        row = raw.iloc[i].fillna("").astype(str)
        if row.str.contains("Code", case=False).any():
            df = raw.iloc[i + 1:].copy()
            df.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in raw.iloc[i]]
            return df.reset_index(drop=True)
    raise ValueError(f"Could not find a header row containing 'Code' in {path}")


def find_column(df: pd.DataFrame, keyword: str) -> str:
    """Return the first column whose name contains keyword (case-insensitive)."""
    for col in df.columns:
        if keyword.lower() in col.lower():
            return col
    raise KeyError(f"No column containing '{keyword}'. Columns: {list(df.columns)}")


def clean_code(value) -> str:
    text = "" if pd.isna(value) else str(value).strip()
    if text.endswith(".0"):  # in case Excel stored it as a number
        text = text[:-2]
    return text


def clean_title(value) -> str:
    text = "" if pd.isna(value) else re.sub(r"\s+", " ", str(value)).strip()
    return re.sub(r"(?<=[a-z)])T$", "", text)  # trailing superscript-T marker


def level_of(code: str) -> int:
    return 2 if "-" in code else len(code)


def build_sector_map(codes: pd.Series) -> dict[str, str]:
    """Map every 2-digit prefix to its sector code, e.g. '32' -> '31-33'."""
    sector_of = {}
    for code in codes:
        if "-" in code:
            start, end = code.split("-")
            for n in range(int(start), int(end) + 1):
                sector_of[str(n)] = code
        elif len(code) == 2:
            sector_of[code] = code
    return sector_of


def parent_of(code: str, sector_of: dict[str, str]) -> str | None:
    level = level_of(code)
    if level == 2:
        return None
    if level == 3:
        return sector_of.get(code[:2])
    return code[:-1]


def main() -> None:
    codes_raw = read_with_detected_header(CODES_FILE)
    code_col = find_column(codes_raw, "Code")
    title_col = find_column(codes_raw, "Title")
    print(f"Codes file: {len(codes_raw):,} rows; using columns '{code_col}' and '{title_col}'")

    naics = pd.DataFrame({
        "naics_code": codes_raw[code_col].map(clean_code),
        "title": codes_raw[title_col].map(clean_title),
    })
    blank = naics["naics_code"] == ""
    print(f"Dropped blank-code rows: {blank.sum():,}")
    naics = naics[~blank]

    valid = naics["naics_code"].str.fullmatch(r"\d{2,6}|\d{2}-\d{2}")
    if (~valid).any():
        print(f"Dropped rows with unexpected code format: {(~valid).sum():,} -> {naics.loc[~valid, 'naics_code'].tolist()[:10]}")
    naics = naics[valid]

    dupes = naics["naics_code"].duplicated()
    print(f"Dropped duplicate codes: {dupes.sum():,}")
    naics = naics[~dupes].copy()

    sector_of = build_sector_map(naics["naics_code"])
    naics["level"] = naics["naics_code"].map(level_of)
    naics["parent_code"] = naics["naics_code"].map(lambda c: parent_of(c, sector_of))

    # Every parent must exist in the table (it will be a foreign key).
    known = set(naics["naics_code"])
    orphans = naics[naics["parent_code"].notna() & ~naics["parent_code"].isin(known)]
    print(f"Codes whose parent is missing from the file: {len(orphans):,}")
    if len(orphans):
        print(orphans.head(10).to_string(index=False))

    # Descriptions
    desc_raw = read_with_detected_header(DESCRIPTIONS_FILE)
    desc_code_col = find_column(desc_raw, "Code")
    desc_text_col = find_column(desc_raw, "Description")
    descriptions = pd.DataFrame({
        "naics_code": desc_raw[desc_code_col].map(clean_code),
        "description": desc_raw[desc_text_col].fillna("").astype(str).str.strip(),
    })
    descriptions = descriptions[descriptions["naics_code"] != ""].drop_duplicates("naics_code")
    naics = naics.merge(descriptions, on="naics_code", how="left")
    print(f"Codes with a description: {naics['description'].fillna('').ne('').sum():,} of {len(naics):,}")

    naics["in_scope"] = naics["naics_code"].isin(IN_SCOPE).astype(int)
    naics["data_source"] = "REAL"

    missing_scope = IN_SCOPE - set(naics["naics_code"])
    if missing_scope:
        raise SystemExit(f"ERROR: project codes missing from the NAICS file: {sorted(missing_scope)}")

    print("\nOur 5 codes and their chain up to the sector:")
    by_code = naics.set_index("naics_code")
    for code in sorted(IN_SCOPE):
        chain, current = [], code
        while current is not None:
            chain.append(f"{current} {by_code.at[current, 'title']}")
            parent = by_code.at[current, "parent_code"]
            current = None if pd.isna(parent) else parent
        print("  " + "  ->  ".join(chain))

    print("\nRows per level:")
    print(naics["level"].value_counts().sort_index().to_string())

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    naics = naics[["naics_code", "title", "level", "parent_code", "description", "in_scope", "data_source"]]
    naics.to_csv(OUT_FILE, index=False)
    print(f"\nSaved {len(naics):,} rows to {OUT_FILE}")


if __name__ == "__main__":
    main()
