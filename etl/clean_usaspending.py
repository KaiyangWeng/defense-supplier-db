"""Clean the USAspending download into one CSV per database table (issue #9).

Input: data/raw/usaspending_ne_dod_fy22-26/ (from the data-2026-11-18 release)
    *PrimeAwardSummaries*.csv   one row per contract
    *PrimeTransactions*.csv     one row per contract action
    *Subawards*.csv             subcontracts received by New England companies

Output: data/processed/
    agency.csv              DoD sub-agencies (Army, Navy, Air Force, DLA, ...)
    contracting_office.csv  awarding offices, each belonging to one sub-agency
    psc.csv                 Product or Service Codes, flagged service / IT
    company.csv             every company (prime recipients, subawardees, and the
                            primes above those subawardees), one row per UEI
    contract_award.csv      contract details (NOT used for spending totals)
    award_transaction.csv   every action FY2022-26; ALL spending comes from here
    subaward.csv            subcontracts

Rules follow docs/DATA_CLEANING.md:
  - Spending = sum of transaction federal_action_obligation, FY2022-26.
    Award total_obligated_amount is a lifetime value and is kept only for reference.
  - Companies are identified by UEI, never by name. When a UEI has several
    spellings, the name from its most recent action is used.
  - Negative obligations (deobligations) are kept.
  - PSC is kept on every award so queries can include or exclude services / IT.
  - Every table gets data_source = 'REAL'.

Usage (from the repo root):
    python etl/clean_usaspending.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

DATA_DIR = Path("data/raw/usaspending_ne_dod_fy22-26")
OUT_DIR = Path("data/processed")
FISCAL_YEARS = set(range(2022, 2027))

# Totals from docs/DATA_CLEANING.md (explore_usaspending.py, 2026-11-18), used as a check.
EXPECTED_TOTALS = {
    "332710": 25_087_110,
    "332721": 2_544_467,
    "332722": 750_805_425,
    "336412": 35_642_894_848,
    "336413": 12_365_641_126,
}

AWARD_COLUMNS = [
    "contract_award_unique_key", "award_id_piid", "parent_award_id_piid",
    "recipient_uei", "naics_code", "product_or_service_code", "product_or_service_code_description",
    "awarding_sub_agency_code", "awarding_office_code",
    "award_type", "award_base_action_date", "award_latest_action_date",
    "period_of_performance_start_date", "period_of_performance_current_end_date",
    "total_obligated_amount", "potential_total_value_of_award",
    "prime_award_base_transaction_description", "solicitation_identifier",
]
# Useful for the analysis if present; the script works without them.
OPTIONAL_AWARD_COLUMNS = [
    "extent_competed_code", "extent_competed",
    "type_of_set_aside_code", "type_of_set_aside",
    "number_of_offers_received",
]

TRANSACTION_COLUMNS = [
    "contract_transaction_unique_key", "contract_award_unique_key",
    "award_id_piid", "parent_award_id_piid", "award_type",
    "product_or_service_code", "product_or_service_code_description",
    "modification_number", "action_date", "action_date_fiscal_year",
    "federal_action_obligation", "action_type",
    "contracting_officers_determination_of_business_size",
    "naics_code", "recipient_uei", "recipient_name", "recipient_parent_uei", "recipient_parent_name",
    "cage_code", "recipient_city_name", "recipient_state_code", "recipient_zip_4_code", "recipient_country_code",
    "awarding_agency_code", "awarding_agency_name",
    "awarding_sub_agency_code", "awarding_sub_agency_name",
    "awarding_office_code", "awarding_office_name",
]

SUBAWARD_COLUMNS = [
    "prime_award_unique_key", "prime_award_piid", "prime_award_naics_code",
    "prime_awardee_uei", "prime_awardee_name", "prime_awardee_parent_uei", "prime_awardee_parent_name",
    "prime_awardee_city_name", "prime_awardee_state_code", "prime_awardee_zip_code", "prime_awardee_country_code",
    "subaward_sam_report_id", "subaward_number", "subaward_amount",
    "subaward_action_date", "subaward_action_date_fiscal_year", "subaward_description",
    "subawardee_uei", "subawardee_name", "subawardee_parent_uei", "subawardee_parent_name",
    "subawardee_city_name", "subawardee_state_code", "subawardee_zip_code", "subawardee_country_code",
]


# ---------------------------------------------------------------- helpers

def find_csv(pattern: str) -> Path:
    matches = sorted(DATA_DIR.glob(pattern))
    if len(matches) != 1:
        raise FileNotFoundError(f"Expected one file matching {pattern} in {DATA_DIR}, found {len(matches)}")
    return matches[0]


def read_csv(path: Path, required: list[str], optional: list[str] | None = None) -> pd.DataFrame:
    """Read only the needed columns, all as text. Blank strings become missing values."""
    header = pd.read_csv(path, nrows=0).columns
    missing = [c for c in required if c not in header]
    if missing:
        raise KeyError(f"{path.name} is missing required columns: {missing}")
    present_optional = [c for c in (optional or []) if c in header]
    if optional:
        skipped = sorted(set(optional) - set(present_optional))
        if skipped:
            print(f"  (optional columns not in file, skipped: {skipped})")
    df = pd.read_csv(path, usecols=required + present_optional, dtype=str, keep_default_na=False)
    for col in df.columns:
        df[col] = df[col].str.strip()
    return df.replace("", pd.NA)


def money(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").round(2)


def clean_date(series: pd.Series, label: str) -> pd.Series:
    """Return YYYY-MM-DD text; report values that are present but unparseable."""
    parsed = pd.to_datetime(series, errors="coerce")
    bad = series.notna() & parsed.isna()
    if bad.any():
        print(f"  WARNING: {bad.sum():,} unparseable dates in {label}, set to NULL")
    return parsed.dt.strftime("%Y-%m-%d")


def most_common(df: pd.DataFrame, key: str, value: str) -> pd.Series:
    """For each key, the most frequent non-missing value (ties: alphabetical)."""
    counts = df.dropna(subset=[key, value]).groupby([key, value]).size().reset_index(name="n")
    counts = counts.sort_values(["n", value], ascending=[False, True])
    return counts.drop_duplicates(key).set_index(key)[value]


def save(df: pd.DataFrame, name: str) -> None:
    df = df.copy()
    df["data_source"] = "REAL"
    path = OUT_DIR / f"{name}.csv"
    df.to_csv(path, index=False)
    print(f"  saved {len(df):>9,} rows -> {path}")


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


# ---------------------------------------------------------------- tables

def build_agency_tables(tx: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    section("agency + contracting_office")
    agency = pd.DataFrame({"agency_code": tx["awarding_sub_agency_code"].dropna().unique()})
    agency["agency_name"] = agency["agency_code"].map(most_common(tx, "awarding_sub_agency_code", "awarding_sub_agency_name"))
    agency["parent_agency_code"] = agency["agency_code"].map(most_common(tx, "awarding_sub_agency_code", "awarding_agency_code"))
    agency["parent_agency_name"] = agency["agency_code"].map(most_common(tx, "awarding_sub_agency_code", "awarding_agency_name"))

    office = pd.DataFrame({"office_code": tx["awarding_office_code"].dropna().unique()})
    office["office_name"] = office["office_code"].map(most_common(tx, "awarding_office_code", "awarding_office_name"))
    office["agency_code"] = office["office_code"].map(most_common(tx, "awarding_office_code", "awarding_sub_agency_code"))

    multi = tx.dropna(subset=["awarding_office_code"]).groupby("awarding_office_code")["awarding_sub_agency_code"].nunique()
    if (multi > 1).any():
        print(f"  NOTE: {(multi > 1).sum()} offices appear under more than one sub-agency; the most common one was kept")
    print(agency.to_string(index=False))
    return agency.sort_values("agency_code"), office.sort_values("office_code")


def build_psc(awards: pd.DataFrame, tx: pd.DataFrame) -> pd.DataFrame:
    section("psc")
    cols = ["product_or_service_code", "product_or_service_code_description"]
    psc = pd.concat([awards[cols], tx[cols]], ignore_index=True).dropna(subset=["product_or_service_code"])
    table = pd.DataFrame({"psc_code": psc["product_or_service_code"].str.upper().unique()})
    names = most_common(psc.assign(product_or_service_code=psc["product_or_service_code"].str.upper()),
                        "product_or_service_code", "product_or_service_code_description")
    table["psc_description"] = table["psc_code"].map(names)
    # Service PSCs start with a letter; IT PSCs start with 7 (same rule as explore_usaspending.py).
    table["is_service"] = table["psc_code"].str[:1].str.isalpha().astype(int)
    table["is_it"] = table["psc_code"].str.startswith("7").astype(int)
    print(f"  {len(table):,} PSC codes ({table['is_service'].sum():,} service, {table['is_it'].sum():,} IT)")
    return table.sort_values("psc_code")


def build_company(tx: pd.DataFrame, subs: pd.DataFrame) -> pd.DataFrame:
    section("company")
    cols = ["uei", "company_name", "parent_uei", "parent_name", "cage_code",
            "city", "state_code", "zip_code", "country_code", "action_date", "source_role"]

    prime = pd.DataFrame({
        "uei": tx["recipient_uei"], "company_name": tx["recipient_name"],
        "parent_uei": tx["recipient_parent_uei"], "parent_name": tx["recipient_parent_name"],
        "cage_code": tx["cage_code"], "city": tx["recipient_city_name"],
        "state_code": tx["recipient_state_code"], "zip_code": tx["recipient_zip_4_code"],
        "country_code": tx["recipient_country_code"], "action_date": tx["action_date"],
        "source_role": "1_prime_ne",
    })
    sub = pd.DataFrame({
        "uei": subs["subawardee_uei"], "company_name": subs["subawardee_name"],
        "parent_uei": subs["subawardee_parent_uei"], "parent_name": subs["subawardee_parent_name"],
        "cage_code": pd.NA, "city": subs["subawardee_city_name"],
        "state_code": subs["subawardee_state_code"], "zip_code": subs["subawardee_zip_code"],
        "country_code": subs["subawardee_country_code"], "action_date": subs["subaward_action_date"],
        "source_role": "2_subawardee",
    })
    # The primes above our subawardees can be anywhere in the U.S.; they are needed as foreign keys.
    upstream = pd.DataFrame({
        "uei": subs["prime_awardee_uei"], "company_name": subs["prime_awardee_name"],
        "parent_uei": subs["prime_awardee_parent_uei"], "parent_name": subs["prime_awardee_parent_name"],
        "cage_code": pd.NA, "city": subs["prime_awardee_city_name"],
        "state_code": subs["prime_awardee_state_code"], "zip_code": subs["prime_awardee_zip_code"],
        "country_code": subs["prime_awardee_country_code"], "action_date": subs["subaward_action_date"],
        "source_role": "3_upstream_prime",
    })
    allrows = pd.concat([prime, sub, upstream], ignore_index=True)[cols]

    no_uei = allrows["uei"].isna()
    print(f"  rows with no UEI (cannot be identified, dropped from company table): {no_uei.sum():,}")
    allrows = allrows[~no_uei].copy()
    allrows["uei"] = allrows["uei"].str.upper()

    names_per_uei = allrows.dropna(subset=["company_name"]).groupby("uei")["company_name"].nunique()
    print(f"  UEIs with more than one name spelling: {(names_per_uei > 1).sum():,} (name from the most recent prime action kept)")

    # Prefer data from the prime transactions file, then the most recent action.
    allrows["sort_date"] = pd.to_datetime(allrows["action_date"], errors="coerce")
    allrows = allrows.sort_values(["uei", "source_role", "sort_date"], ascending=[True, True, False])
    company = allrows.groupby("uei", as_index=False).first()  # first non-null value per column

    roles = allrows.groupby("uei")["source_role"].agg(lambda s: set(s))
    company["is_ne_prime_recipient"] = company["uei"].map(lambda u: int("1_prime_ne" in roles[u]))
    company["is_ne_subawardee"] = company["uei"].map(lambda u: int("2_subawardee" in roles[u]))
    company["zip5"] = company["zip_code"].str[:5]
    company["parent_uei"] = company["parent_uei"].str.upper()

    company = company[["uei", "company_name", "parent_uei", "parent_name", "cage_code",
                       "city", "state_code", "zip5", "country_code",
                       "is_ne_prime_recipient", "is_ne_subawardee"]]
    print(f"  {len(company):,} companies: {company['is_ne_prime_recipient'].sum():,} NE prime recipients, "
          f"{company['is_ne_subawardee'].sum():,} NE subawardees, "
          f"{((company['is_ne_prime_recipient'] == 0) & (company['is_ne_subawardee'] == 0)).sum():,} upstream primes only")
    return company.sort_values("uei")


def build_contract_award(awards: pd.DataFrame) -> pd.DataFrame:
    section("contract_award")
    dupes = awards["contract_award_unique_key"].duplicated()
    if dupes.any():
        print(f"  WARNING: {dupes.sum():,} duplicate award keys dropped")
    awards = awards[~dupes]

    out = pd.DataFrame({
        "award_key": awards["contract_award_unique_key"],
        "piid": awards["award_id_piid"],
        "parent_piid": awards["parent_award_id_piid"],
        "recipient_uei": awards["recipient_uei"].str.upper(),
        "naics_code": awards["naics_code"],
        "psc_code": awards["product_or_service_code"].str.upper(),
        "agency_code": awards["awarding_sub_agency_code"],
        "office_code": awards["awarding_office_code"],
        "award_type": awards["award_type"],
        "base_action_date": clean_date(awards["award_base_action_date"], "award_base_action_date"),
        "latest_action_date": clean_date(awards["award_latest_action_date"], "award_latest_action_date"),
        "pop_start_date": clean_date(awards["period_of_performance_start_date"], "period_of_performance_start_date"),
        "pop_end_date": clean_date(awards["period_of_performance_current_end_date"], "period_of_performance_current_end_date"),
        "lifetime_obligated_amount": money(awards["total_obligated_amount"]),
        "potential_total_value": money(awards["potential_total_value_of_award"]),
        "description": awards["prime_award_base_transaction_description"],
        "solicitation_id": awards["solicitation_identifier"],
    })
    for col in OPTIONAL_AWARD_COLUMNS:
        if col in awards.columns:
            out[col] = awards[col]

    out["record_origin"] = "awards_file"
    print(f"  {len(out):,} awards; NAICS values: {sorted(out['naics_code'].dropna().unique())}")
    print(f"  awards with no recipient UEI: {out['recipient_uei'].isna().sum():,}")
    print(f"  awards with no PSC: {out['psc_code'].isna().sum():,}")
    return out


def add_missing_awards(awards: pd.DataFrame, tx: pd.DataFrame) -> pd.DataFrame:
    """Some transactions point to an award that is not in the awards file. Their money is real,
    so instead of dropping them we rebuild a minimal award row from the award's latest transaction."""
    section("contract_award: awards missing from the awards file")
    missing = tx[~tx["contract_award_unique_key"].isin(set(awards["award_key"]))].copy()
    if missing.empty:
        print("  none")
        return awards
    missing["obligation"] = money(missing["federal_action_obligation"]).fillna(0)
    missing["sort_date"] = pd.to_datetime(missing["action_date"], errors="coerce")
    print(f"  {len(missing):,} transactions, {missing['contract_award_unique_key'].nunique():,} awards, "
          f"${missing['obligation'].sum():,.0f} obligated")
    print(missing.groupby("naics_code")["obligation"].agg(["count", "sum"]).to_string())

    latest = missing.sort_values("sort_date").groupby("contract_award_unique_key").last().reset_index()
    first = missing.sort_values("sort_date").groupby("contract_award_unique_key")["action_date"].first()
    stubs = pd.DataFrame({
        "award_key": latest["contract_award_unique_key"],
        "piid": latest["award_id_piid"],
        "parent_piid": latest["parent_award_id_piid"],
        "recipient_uei": latest["recipient_uei"].str.upper(),
        "naics_code": latest["naics_code"],
        "psc_code": latest["product_or_service_code"].str.upper(),
        "agency_code": latest["awarding_sub_agency_code"],
        "office_code": latest["awarding_office_code"],
        "award_type": latest["award_type"],
        "base_action_date": clean_date(latest["contract_award_unique_key"].map(first), "stub base date"),
        "latest_action_date": clean_date(latest["action_date"], "stub latest date"),
        "record_origin": "transactions_only",
    })
    print(f"  added {len(stubs):,} award rows built from transactions (record_origin = 'transactions_only')")
    return pd.concat([awards, stubs], ignore_index=True)


def build_transactions(tx: pd.DataFrame, award_keys: set[str]) -> pd.DataFrame:
    section("award_transaction")
    out = pd.DataFrame({
        "transaction_key": tx["contract_transaction_unique_key"],
        "award_key": tx["contract_award_unique_key"],
        "modification_number": tx["modification_number"],
        "action_date": clean_date(tx["action_date"], "action_date"),
        "fiscal_year": pd.to_numeric(tx["action_date_fiscal_year"], errors="coerce").astype("Int64"),
        "obligation": money(tx["federal_action_obligation"]),
        "action_type": tx["action_type"],
        "business_size": tx["contracting_officers_determination_of_business_size"],
    })

    in_period = out["fiscal_year"].isin(FISCAL_YEARS)
    print(f"  rows outside FY2022-26 dropped: {(~in_period).sum():,}")
    out = out[in_period]

    dupes = out["transaction_key"].duplicated()
    print(f"  duplicate transaction keys dropped: {dupes.sum():,}")
    out = out[~dupes]

    missing_amount = out["obligation"].isna()
    print(f"  blank obligations set to 0: {missing_amount.sum():,}")
    out["obligation"] = out["obligation"].fillna(0)
    print(f"  negative obligations kept (deobligations): {(out['obligation'] < 0).sum():,}")

    orphans = ~out["award_key"].isin(award_keys)
    print(f"  transactions whose award is not in the awards file: {orphans.sum():,}")
    if orphans.any():
        print("  WARNING: these would break the foreign key to contract_award")
    return out


def build_subawards(subs: pd.DataFrame, award_keys: set[str]) -> pd.DataFrame:
    section("subaward")
    out = pd.DataFrame({
        "sam_report_id": subs["subaward_sam_report_id"],
        "prime_award_key": subs["prime_award_unique_key"],
        "prime_piid": subs["prime_award_piid"],
        "prime_naics_code": subs["prime_award_naics_code"],
        "prime_uei": subs["prime_awardee_uei"].str.upper(),
        "subawardee_uei": subs["subawardee_uei"].str.upper(),
        "subaward_number": subs["subaward_number"],
        "amount": money(subs["subaward_amount"]),
        "action_date": clean_date(subs["subaward_action_date"], "subaward_action_date"),
        "fiscal_year": pd.to_numeric(subs["subaward_action_date_fiscal_year"], errors="coerce").astype("Int64"),
        "description": subs["subaward_description"],
    })

    report_ids_ok = out["sam_report_id"].notna().all() and not out["sam_report_id"].duplicated().any()
    if report_ids_ok:
        print("  subaward_sam_report_id is unique and complete: use it as the primary key")
    else:
        print(f"  subaward_sam_report_id is not a usable key "
              f"({out['sam_report_id'].isna().sum():,} blank, {out['sam_report_id'].duplicated().sum():,} duplicated); "
              "added surrogate subaward_id")
    out.insert(0, "subaward_id", range(1, len(out) + 1))

    exact_dupes = out.drop(columns=["subaward_id"]).duplicated()
    print(f"  fully duplicated rows (kept, flagged for review): {exact_dupes.sum():,}")

    in_our_awards = out["prime_award_key"].isin(award_keys)
    print(f"  subawards whose prime contract is in our contract_award table: {in_our_awards.sum():,} of {len(out):,}")
    print("  -> prime_award_key cannot be a foreign key (most primes are outside New England); "
          "link through prime_uei -> company instead")
    return out


def validate(transactions: pd.DataFrame, awards: pd.DataFrame, tx_raw: pd.DataFrame) -> None:
    section("Check against DATA_CLEANING.md totals")
    joined = transactions.merge(awards[["award_key", "naics_code"]], on="award_key", how="left")
    by_award_naics = joined.groupby("naics_code")["obligation"].sum()

    raw = tx_raw.assign(obligation=money(tx_raw["federal_action_obligation"]).fillna(0),
                        fy=pd.to_numeric(tx_raw["action_date_fiscal_year"], errors="coerce"))
    by_tx_naics = raw[raw["fy"].isin(FISCAL_YEARS)].groupby("naics_code")["obligation"].sum()

    all_ok = True
    for code, expected in EXPECTED_TOTALS.items():
        got = by_award_naics.get(code, 0)
        ok = abs(got - expected) < 1
        all_ok &= ok
        print(f"  {code}: expected ${expected:>16,.0f}   cleaned (join to award NAICS) ${got:>16,.0f}   "
              f"{'OK' if ok else 'MISMATCH'}")

    award_naics = raw["contract_award_unique_key"].map(awards.set_index("award_key")["naics_code"])
    mismatch = (raw["naics_code"].fillna("") != award_naics.fillna("")).sum()
    print(f"\n  transactions whose own NAICS differs from their award's NAICS: {mismatch:,}")
    if mismatch:
        print("  (If totals show MISMATCH, this is why: explore_usaspending.py grouped by the transaction's NAICS.)")
        print(by_tx_naics.map("${:,.0f}".format).to_string())
    print("\nALL TOTALS MATCH" if all_ok else "\nSOME TOTALS DO NOT MATCH: read the notes above before loading")


# ---------------------------------------------------------------- main

def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    section("Reading raw files")
    print("  awards...")
    awards_raw = read_csv(find_csv("*PrimeAwardSummaries*.csv"), AWARD_COLUMNS, OPTIONAL_AWARD_COLUMNS)
    print(f"  {len(awards_raw):,} rows")
    print("  transactions (largest file, may take a minute)...")
    tx_raw = read_csv(find_csv("*PrimeTransactions*.csv"), TRANSACTION_COLUMNS)
    print(f"  {len(tx_raw):,} rows")
    print("  subawards...")
    subs_raw = read_csv(find_csv("*Subawards*.csv"), SUBAWARD_COLUMNS)
    print(f"  {len(subs_raw):,} rows")

    agency, office = build_agency_tables(tx_raw)
    psc = build_psc(awards_raw, tx_raw)
    company = build_company(tx_raw, subs_raw)
    awards = build_contract_award(awards_raw)
    awards = add_missing_awards(awards, tx_raw)
    award_keys = set(awards["award_key"])
    transactions = build_transactions(tx_raw, award_keys)
    subawards = build_subawards(subs_raw, award_keys)

    section("Foreign key checks")
    company_ids = set(company["uei"])
    checks = {
        "contract_award.recipient_uei -> company": awards["recipient_uei"].dropna().isin(company_ids),
        "contract_award.psc_code -> psc": awards["psc_code"].dropna().isin(set(psc["psc_code"])),
        "contract_award.agency_code -> agency": awards["agency_code"].dropna().isin(set(agency["agency_code"])),
        "contract_award.office_code -> contracting_office": awards["office_code"].dropna().isin(set(office["office_code"])),
        "subaward.subawardee_uei -> company": subawards["subawardee_uei"].dropna().isin(company_ids),
        "subaward.prime_uei -> company": subawards["prime_uei"].dropna().isin(company_ids),
    }
    for name, ok in checks.items():
        print(f"  {name}: {(~ok).sum():,} broken of {len(ok):,}")

    validate(transactions, awards, tx_raw)

    section("Saving")
    save(agency, "agency")
    save(office, "contracting_office")
    save(psc, "psc")
    save(company, "company")
    save(awards, "contract_award")
    save(transactions, "award_transaction")
    save(subawards, "subaward")


if __name__ == "__main__":
    main()
