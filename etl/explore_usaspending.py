"""Scope check for issue #6: summarize the USAspending download by NAICS code.

This is an exploration script, not part of the load pipeline. It reads the three
CSVs from the USAspending Advanced Search download (prime awards, prime
transactions, subawards) and prints the numbers we need to finalize scope:

  1. Row counts per file (to explain differences from the download dialog).
  2. Per NAICS code, using TRANSACTIONS dated FY2022-FY2026:
     obligations, number of awards, distinct recipients, top-3 share.
     Transactions are used because award-level totals are lifetime values.
  3. The same metrics rolled up to the 4-digit level (e.g. 3327).
  4. Lifetime award totals vs. FY2022-26 transaction totals, per NAICS.
  5. How much money sits under service (letter) or IT (7xxx) PSC codes.
  6. Values of the business-size field, so we know how to compute small-business share.
  7. Subawards: totals, distinct subrecipients, and how many are in New England.

Usage (from the repo root):
    python etl/explore_usaspending.py
    python etl/explore_usaspending.py --data-dir data/raw/usaspending_ne_dod_fy22-26
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

DEFAULT_DATA_DIR = Path("data/raw/usaspending_ne_dod_fy22-26")
SUMMARY_OUT = Path("data/processed/scope_check_naics_summary.csv")
FISCAL_YEARS = range(2022, 2027)  # FY2022-FY2026 inclusive
NEW_ENGLAND = {"MA", "CT", "RI", "NH", "VT", "ME"}

TRANSACTION_COLUMNS = [
    "contract_award_unique_key",
    "federal_action_obligation",
    "action_date_fiscal_year",
    "recipient_uei",
    "recipient_name",
    "recipient_state_code",
    "naics_code",
    "product_or_service_code",
    "contracting_officers_determination_of_business_size",
]

AWARD_COLUMNS = [
    "contract_award_unique_key",
    "total_obligated_amount",
    "naics_code",
]

SUBAWARD_COLUMNS = [
    "prime_award_unique_key",
    "prime_award_naics_code",
    "subaward_amount",
    "subaward_action_date_fiscal_year",
    "subawardee_uei",
    "subawardee_name",
    "subawardee_state_code",
]


def find_csv(data_dir: Path, pattern: str) -> Path:
    """Return the single CSV in data_dir whose name matches pattern."""
    matches = sorted(data_dir.glob(pattern))
    if len(matches) != 1:
        raise FileNotFoundError(f"Expected one file matching {pattern} in {data_dir}, found {len(matches)}")
    return matches[0]


def read_columns(path: Path, columns: list[str]) -> pd.DataFrame:
    """Read only the listed columns, everything as text, so codes keep leading zeros."""
    return pd.read_csv(path, usecols=columns, dtype=str, keep_default_na=False)


def to_number(series: pd.Series) -> pd.Series:
    """Convert a text column to numbers; blanks become 0."""
    return pd.to_numeric(series, errors="coerce").fillna(0.0)


def top_n_share(amount_by_recipient: pd.Series, n: int = 3) -> float:
    """Share of the total held by the n largest recipients (positive totals only)."""
    positive = amount_by_recipient[amount_by_recipient > 0]
    if positive.sum() == 0:
        return 0.0
    return positive.nlargest(n).sum() / positive.sum()


def summarize_group(group: pd.DataFrame) -> pd.Series:
    """Metrics for one NAICS code (or one roll-up group) of transactions."""
    by_recipient = group.groupby("recipient_uei")["obligation"].sum()
    top = by_recipient.nlargest(1)
    top_uei = top.index[0] if len(top) else ""
    top_name = group.loc[group["recipient_uei"] == top_uei, "recipient_name"].iloc[0] if top_uei else ""
    return pd.Series(
        {
            "obligations": group["obligation"].sum(),
            "awards": group["contract_award_unique_key"].nunique(),
            "recipients_positive": int((by_recipient > 0).sum()),
            "top3_share": top_n_share(by_recipient),
            "top_recipient": top_name,
            "top_recipient_share": top_n_share(by_recipient, 1),
        }
    )


def summarize_by(transactions: pd.DataFrame, key: str) -> pd.DataFrame:
    """Apply summarize_group to every value of key, largest obligations first."""
    rows = {value: summarize_group(group) for value, group in transactions.groupby(key)}
    return pd.DataFrame(rows).T.sort_values("obligations", ascending=False)


def print_section(title: str) -> None:
    print(f"\n{'=' * 80}\n{title}\n{'=' * 80}")


def load_transactions(path: Path) -> pd.DataFrame:
    """Load transactions and keep only FY2022-FY2026 actions."""
    df = read_columns(path, TRANSACTION_COLUMNS)
    print(f"Transactions file rows: {len(df):,}")
    df["obligation"] = to_number(df["federal_action_obligation"])
    df["fiscal_year"] = pd.to_numeric(df["action_date_fiscal_year"], errors="coerce")
    in_period = df["fiscal_year"].isin(FISCAL_YEARS)
    print(f"Transactions outside FY2022-26 (dropped): {(~in_period).sum():,}")
    df = df[in_period].copy()
    df["naics_4digit"] = df["naics_code"].str[:4]
    return df


def report_naics(transactions: pd.DataFrame) -> pd.DataFrame:
    print_section("Per NAICS code (transactions, FY2022-26)")
    summary = summarize_by(transactions, "naics_code")
    print(summary.to_string(formatters={
        "obligations": "${:,.0f}".format,
        "top3_share": "{:.1%}".format,
        "top_recipient_share": "{:.1%}".format,
    }))

    print_section("Rolled up to 4-digit NAICS (e.g. 3327 = 332710 + 332721 + 332722)")
    rollup = summarize_by(transactions, "naics_4digit")
    print(rollup.to_string(formatters={
        "obligations": "${:,.0f}".format,
        "top3_share": "{:.1%}".format,
        "top_recipient_share": "{:.1%}".format,
    }))
    return summary


def report_states(transactions: pd.DataFrame) -> None:
    print_section("Obligations by recipient state")
    by_state = transactions.groupby("recipient_state_code")["obligation"].sum().sort_values(ascending=False)
    print(by_state.map("${:,.0f}".format).to_string())


def report_psc(transactions: pd.DataFrame) -> None:
    print_section("Obligations under service (letter) or IT (7xxx) PSC codes, per NAICS")
    psc = transactions["product_or_service_code"].str.upper()
    transactions = transactions.assign(
        psc_service=psc.str[:1].str.isalpha(),
        psc_it=psc.str.startswith("7"),
    )
    rows = {}
    for naics, group in transactions.groupby("naics_code"):
        total = group["obligation"].sum()
        rows[naics] = {
            "total": total,
            "service_psc_share": group.loc[group["psc_service"], "obligation"].sum() / total if total else 0,
            "it_psc_share": group.loc[group["psc_it"], "obligation"].sum() / total if total else 0,
        }
    print(pd.DataFrame(rows).T.to_string(formatters={
        "total": "${:,.0f}".format,
        "service_psc_share": "{:.1%}".format,
        "it_psc_share": "{:.1%}".format,
    }))


def report_business_size(transactions: pd.DataFrame) -> None:
    print_section("Business size field (contracting officer's determination)")
    size = transactions.groupby("contracting_officers_determination_of_business_size")["obligation"].agg(["count", "sum"])
    print(size.to_string(formatters={"sum": "${:,.0f}".format}))


def report_awards(path: Path, transactions: pd.DataFrame) -> None:
    print_section("Lifetime award totals vs. FY2022-26 transaction totals, per NAICS")
    awards = read_columns(path, AWARD_COLUMNS)
    print(f"Awards file rows: {len(awards):,} (distinct award keys: {awards['contract_award_unique_key'].nunique():,})")
    lifetime = awards.assign(amount=to_number(awards["total_obligated_amount"])).groupby("naics_code")["amount"].sum()
    in_period = transactions.groupby("naics_code")["obligation"].sum()
    comparison = pd.DataFrame({"lifetime_award_total": lifetime, "fy22_26_transactions": in_period}).astype(float)
    print(comparison.to_string(float_format="${:,.0f}".format))


def report_subawards(path: Path) -> None:
    print_section("Subawards")
    subs = read_columns(path, SUBAWARD_COLUMNS)
    print(f"Subawards file rows: {len(subs):,}")
    subs["amount"] = to_number(subs["subaward_amount"])
    subs["in_new_england"] = subs["subawardee_state_code"].isin(NEW_ENGLAND)
    print(f"Distinct subrecipients: {subs['subawardee_uei'].nunique():,}")
    print(f"Distinct subrecipients located in New England: {subs.loc[subs['in_new_england'], 'subawardee_uei'].nunique():,}")
    print("\nSubaward rows by fiscal year:")
    print(subs["subaward_action_date_fiscal_year"].value_counts().sort_index().to_string())
    print("\nSubaward dollars by prime award NAICS (all subrecipients / New England subrecipients):")
    by_naics = subs.groupby("prime_award_naics_code").apply(
        lambda g: pd.Series({
            "all_subs": g["amount"].sum(),
            "new_england_subs": g.loc[g["in_new_england"], "amount"].sum(),
            "ne_subrecipients": g.loc[g["in_new_england"], "subawardee_uei"].nunique(),
        }),
        include_groups=False,
    )
    print(by_naics.to_string(float_format="{:,.0f}".format))
    print("\nTop 15 New England subrecipients by subaward dollars:")
    top = (
        subs[subs["in_new_england"]]
        .groupby(["subawardee_name", "subawardee_state_code"])["amount"].sum()
        .nlargest(15)
    )
    print(top.map("${:,.0f}".format).to_string())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args()

    transactions_path = find_csv(args.data_dir, "*PrimeTransactions*.csv")
    awards_path = find_csv(args.data_dir, "*PrimeAwardSummaries*.csv")
    subawards_path = find_csv(args.data_dir, "*Subawards*.csv")

    print_section("Row counts")
    transactions = load_transactions(transactions_path)
    summary = report_naics(transactions)
    report_states(transactions)
    report_psc(transactions)
    report_business_size(transactions)
    report_awards(awards_path, transactions)
    report_subawards(subawards_path)

    SUMMARY_OUT.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(SUMMARY_OUT, index_label="naics_code")
    print(f"\nSaved per-NAICS summary to {SUMMARY_OUT}")


if __name__ == "__main__":
    main()
