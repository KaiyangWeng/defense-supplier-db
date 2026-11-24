"""
Load the cleaned real-data CSVs in data/processed/ into MySQL.

Usage:
    python etl/load.py          # load into the tables created by sql/schema.sql
    python etl/load.py --test   # no schema yet: create simple all-text tables first

Re-running is safe: each table is emptied before it is reloaded.
Mock data (certifications, capabilities, bids) is loaded by etl/generate_mock.py, not here.

Issue #18.
"""
import argparse
import os
import sys

import mysql.connector
import pandas as pd
from dotenv import load_dotenv

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "processed")

# Parent tables first, then the tables that reference them.
LOAD_ORDER = [
    "naics_code",
    "psc",
    "agency",
    "contracting_office",
    "company",
    "company_sam",
    "company_naics",
    "contract_award",
    "award_transaction",
    "opportunity",
    "subaward",
]

BATCH_SIZE = 1000


def connect():
    load_dotenv()
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "defense_supplier_db"),
    )


def table_columns(cur, table):
    """Return {column_name: data_type} for a table, or {} if it doesn't exist."""
    cur.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = %s",
        (table,),
    )
    return {name: dtype for name, dtype in cur.fetchall()}


def create_test_table(cur, table, columns):
    """Test mode only: a throwaway table where every column is TEXT."""
    cur.execute(f"DROP TABLE IF EXISTS `{table}`")
    cols = ", ".join(f"`{c}` TEXT" for c in columns)
    cur.execute(f"CREATE TABLE `{table}` ({cols})")


def to_db_value(value, mysql_type):
    """Turn a CSV cell into something MySQL accepts for that column type."""
    if pd.isna(value):
        return None
    if mysql_type in ("tinyint", "bit"):  # boolean columns
        lowered = str(value).strip().lower()
        if lowered in ("true", "t", "yes", "y", "1"):
            return 1
        if lowered in ("false", "f", "no", "n", "0"):
            return 0
    return value


def load_table(cur, table, test_mode):
    path = os.path.join(DATA_DIR, f"{table}.csv")
    if not os.path.exists(path):
        print(f"  skip  {table}: no file at data/processed/{table}.csv")
        return

    # Read everything as text so codes like ZIPs and NAICS keep their leading zeros.
    df = pd.read_csv(path, dtype=str)

    if test_mode:
        create_test_table(cur, table, df.columns)

    db_cols = table_columns(cur, table)
    if not db_cols:
        print(f"  skip  {table}: table doesn't exist yet (run sql/schema.sql, or use --test)")
        return

    # Only insert columns that exist in both the CSV and the table.
    cols = [c for c in df.columns if c in db_cols]
    dropped = [c for c in df.columns if c not in db_cols]
    if dropped:
        print(f"  note  {table}: CSV columns not in the table, skipped: {', '.join(dropped)}")

    cur.execute(f"DELETE FROM `{table}`")

    col_list = ", ".join(f"`{c}`" for c in cols)
    placeholders = ", ".join(["%s"] * len(cols))
    sql = f"INSERT INTO `{table}` ({col_list}) VALUES ({placeholders})"

    rows = [
        tuple(to_db_value(v, db_cols[c]) for c, v in zip(cols, record))
        for record in df[cols].itertuples(index=False, name=None)
    ]
    for start in range(0, len(rows), BATCH_SIZE):
        cur.executemany(sql, rows[start:start + BATCH_SIZE])

    print(f"  ok    {table}: {len(rows):,} rows")


def main():
    parser = argparse.ArgumentParser(description="Load cleaned CSVs into MySQL.")
    parser.add_argument(
        "--test",
        action="store_true",
        help="create simple all-text tables first (use before sql/schema.sql exists)",
    )
    args = parser.parse_args()

    try:
        conn = connect()
    except mysql.connector.Error as err:
        sys.exit(f"Could not connect to MySQL: {err}\nCheck your .env file (python etl/check_db.py).")

    cur = conn.cursor()
    # Foreign key checks are paused during the bulk load (naics_code refers to itself,
    # and tables are emptied before reloading). They are turned back on at the end.
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    db_name = os.getenv("DB_NAME", "defense_supplier_db")
    print(f"Loading into {db_name}" + (" (test mode)" if args.test else ""))

    try:
        for table in LOAD_ORDER:
            load_table(cur, table, args.test)
        conn.commit()
    except mysql.connector.Error as err:
        conn.rollback()
        sys.exit(f"\nLoad stopped with an error: {err}\nFix it and re-run; re-running is safe.")
    finally:
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        cur.close()
        conn.close()

    print("Done.")


if __name__ == "__main__":
    main()
