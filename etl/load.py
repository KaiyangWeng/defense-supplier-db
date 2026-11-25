"""
Load the cleaned CSVs in data/processed/ (real and mock) into MySQL.

Usage:
    python etl/load.py          # load into the tables created by sql/schema.sql
    python etl/load.py --test   # no schema yet: load into a separate test database
                                # (<DB_NAME>_test) using simple all-text tables

Run order:
    1. sql/schema.sql            create the tables
    2. etl/generate_mock.py      write the mock CSVs (they are committed, so usually skip)
    3. etl/load.py               load real AND mock data (this script)
    4. sql/procedures.sql        stored procedure and trigger

A table can load from more than one file: real rows first, then mock rows
(for example company <- company.csv + company_mock.csv). Each table is emptied
once, then every file listed for it is inserted, so re-running is always safe
and never leaves mock rows behind or loses them.

After loading, every foreign key defined in the schema is checked for broken
links (rows whose parent is missing). Problems are reported, not fatal.

Issues #18 (load script) and #19 (mock data).
"""
from __future__ import annotations

import argparse
import os
import sys

import mysql.connector
import pandas as pd
from dotenv import load_dotenv
from mysql.connector.abstracts import MySQLConnectionAbstract, MySQLCursorAbstract

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "processed")

# Parent tables first, then the tables that reference them.
LOAD_ORDER = [
    # reference tables
    "naics_code",
    "psc",
    "agency",
    "contracting_office",
    "certification",                       # mock
    "capability",                          # mock
    # companies (real + mock shops)
    "company",
    "company_sam",
    "company_naics",
    "company_certification",               # mock
    "company_capability",                  # mock
    # spending (real)
    "contract_award",
    "award_transaction",
    "subaward",
    # opportunities (real) and their mock requirements
    "opportunity",
    "opportunity_cert_requirement",        # mock
    "opportunity_capability_requirement",  # mock
    "opportunity_itar",                    # mock
    "bid",                                 # mock
]

# Only company and company_naics hold both real and mock rows, so only they load
# from more than one file. Every other table loads from <table>.csv alone.
EXTRA_FILES = {
    "company": ["company_mock.csv"],
    "company_naics": ["company_naics_mock.csv"],
}

# Large real files kept out of Git (download them from Release data-processed-2026-11-21).
# The load stops if these are missing, so a partial database is never created by accident.
REQUIRED_FILES = {"contract_award.csv", "award_transaction.csv"}

BATCH_SIZE = 1000

# MySQL error 1044: the user isn't allowed to create or use this database.
ER_DBACCESS_DENIED = 1044


def files_for(table: str) -> list[str]:
    """All CSV files that feed a table, in load order (real first, then mock)."""
    return [f"{table}.csv"] + EXTRA_FILES.get(table, [])


def connect(test_mode: bool) -> tuple[MySQLConnectionAbstract, str]:
    """Connect using .env settings. In test mode, create and use <DB_NAME>_test."""
    load_dotenv()
    db_name = os.getenv("DB_NAME", "defense_supplier_db")
    if test_mode:
        db_name += "_test"  # never touch the real tables in test mode

    conn = mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
    )
    cur = conn.cursor()
    if test_mode:
        try:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}`")
        except mysql.connector.Error as err:
            if err.errno == ER_DBACCESS_DENIED:
                user = os.getenv("DB_USER", "root")
                sys.exit(
                    f"MySQL refused to create the test database '{db_name}' for user '{user}'.\n"
                    f"Run this once in MySQL Workbench as root, then re-run:\n"
                    f"    GRANT ALL PRIVILEGES ON {db_name}.* TO '{user}'@'localhost';\n"
                    f"(See docs/SETUP.md, step 5.)"
                )
            raise
    cur.execute(f"USE `{db_name}`")
    cur.close()
    return conn, db_name


def table_columns(cur: MySQLCursorAbstract, table: str) -> dict[str, str]:
    """Return {column_name: data_type} for a table, or {} if it doesn't exist."""
    cur.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = %s",
        (table,),
    )
    return {name: dtype for name, dtype in cur.fetchall()}


def create_test_table(cur: MySQLCursorAbstract, table: str, columns: list[str]) -> None:
    """Test mode only: a throwaway table where every column is TEXT."""
    cur.execute(f"DROP TABLE IF EXISTS `{table}`")
    cols = ", ".join(f"`{c}` TEXT" for c in columns)
    cur.execute(f"CREATE TABLE `{table}` ({cols})")


def read_csv(path: str) -> pd.DataFrame:
    """Read a CSV with every column as text.

    Codes like ZIPs, NAICS and agency 097 keep their leading zeros.
    Only truly empty cells become NULL (not strings like "NA").
    """
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])


def to_db_value(value: object, mysql_type: str) -> object:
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


def insert_frame(
    cur: MySQLCursorAbstract, table: str, df: pd.DataFrame, db_cols: dict[str, str], filename: str
) -> int:
    """Insert one CSV's rows. Only columns present in both the CSV and the table are used."""
    cols = [c for c in df.columns if c in db_cols]
    dropped = [c for c in df.columns if c not in db_cols]
    if dropped:
        print(f"  note  {table} ({filename}): CSV columns not in the table, skipped: {', '.join(dropped)}")
    if not cols:
        return 0

    col_list = ", ".join(f"`{c}`" for c in cols)
    placeholders = ", ".join(["%s"] * len(cols))
    sql = f"INSERT INTO `{table}` ({col_list}) VALUES ({placeholders})"

    rows = [
        tuple(to_db_value(v, db_cols[c]) for c, v in zip(cols, record))
        for record in df[cols].itertuples(index=False, name=None)
    ]
    for start in range(0, len(rows), BATCH_SIZE):
        cur.executemany(sql, rows[start:start + BATCH_SIZE])
    return len(rows)


def load_table(cur: MySQLCursorAbstract, table: str, test_mode: bool) -> None:
    """Empty one table once, then insert every file that feeds it."""
    main_file, *extra_files = files_for(table)
    frames = []
    for filename in [main_file] + extra_files:
        path = os.path.join(DATA_DIR, filename)
        if os.path.exists(path):
            frames.append((filename, read_csv(path)))
        elif filename == main_file:
            print(f"  skip  {table}: no file at data/processed/{filename}")
            return  # nothing to load; leave the table as it is
        else:
            print(f"  note  {table}: no {filename}, loading real rows only")

    if test_mode:
        # Create the table once, with the columns of all its files combined,
        # so loading the second file doesn't drop the first.
        all_cols: list[str] = []
        for _, df in frames:
            all_cols += [c for c in df.columns if c not in all_cols]
        create_test_table(cur, table, all_cols)

    db_cols = table_columns(cur, table)
    if not db_cols:
        print(f"  skip  {table}: table doesn't exist yet (run sql/schema.sql, or use --test)")
        return

    # Empty the table ONCE, then insert every file.
    cur.execute(f"DELETE FROM `{table}`")
    counts = []
    for filename, df in frames:
        n = insert_frame(cur, table, df, db_cols, filename)
        counts.append(f"{n:,} from {filename}")
    print(f"  ok    {table}: " + "; ".join(counts))


def check_foreign_keys(cur: MySQLCursorAbstract) -> None:
    """Report rows whose foreign key points at a missing parent row.

    Foreign key checks are switched off during the load, and switching them back
    on does not re-check rows that are already there, so we check explicitly.
    Every FK is read from information_schema, so this needs no changes when the
    schema changes. Composite (multi-column) keys are supported.
    """
    cur.execute(
        "SELECT constraint_name, table_name, column_name, "
        "       referenced_table_name, referenced_column_name "
        "FROM information_schema.key_column_usage "
        "WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL "
        "ORDER BY table_name, constraint_name, ordinal_position"
    )
    fks: dict[tuple[str, str, str], list[tuple[str, str]]] = {}
    for constraint, child, child_col, parent, parent_col in cur.fetchall():
        fks.setdefault((child, constraint, parent), []).append((child_col, parent_col))

    print("\nForeign key check")
    if not fks:
        print("  no foreign keys defined (test mode, or sql/schema.sql not loaded yet)")
        return

    problems = 0
    for (child, _constraint, parent), pairs in fks.items():
        # A NULL foreign key is allowed (it means "no parent"), so only check filled-in rows.
        not_null = " AND ".join(f"c.`{cc}` IS NOT NULL" for cc, _ in pairs)
        match = " AND ".join(f"p.`{pc}` = c.`{cc}`" for cc, pc in pairs)
        cur.execute(
            f"SELECT COUNT(*) FROM `{child}` AS c "
            f"WHERE {not_null} AND NOT EXISTS (SELECT 1 FROM `{parent}` AS p WHERE {match})"
        )
        broken = cur.fetchone()[0]
        cols = ", ".join(cc for cc, _ in pairs)
        status = "ok    " if broken == 0 else "BROKEN"
        print(f"  {status} {child}({cols}) -> {parent}: {broken:,} broken links")
        problems += broken > 0
    if problems:
        print(f"  {problems} foreign key(s) have broken links. The data loaded, but fix these.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load cleaned real and mock CSVs into MySQL.")
    parser.add_argument(
        "--test",
        action="store_true",
        help="load into <DB_NAME>_test with all-text tables (use before sql/schema.sql exists)",
    )
    args = parser.parse_args()

    # Check the large files up front, before anything is deleted.
    for filename in sorted(REQUIRED_FILES):
        if not os.path.exists(os.path.join(DATA_DIR, filename)):
            sys.exit(
                f"Missing data/processed/{filename}. Download it from the GitHub Release "
                f"data-processed-2026-11-21 (or re-run etl/clean_usaspending.py), then re-run."
            )

    try:
        conn, db_name = connect(args.test)
    except mysql.connector.Error as err:
        sys.exit(f"Could not connect to MySQL: {err}\nCheck your .env file (python etl/check_db.py).")

    cur = conn.cursor()
    # Foreign key checks are paused during the bulk load (naics_code refers to itself,
    # and tables are emptied before reloading). They are turned back on before the check.
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    print(f"Loading into {db_name}" + (" (test mode)" if args.test else ""))

    try:
        for table in LOAD_ORDER:
            load_table(cur, table, args.test)
        conn.commit()
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        check_foreign_keys(cur)
    except mysql.connector.Error as err:
        conn.rollback()
        sys.exit(f"\nLoad stopped with an error: {err}\nFix it and re-run; re-running is safe.")
    finally:
        cur.close()
        conn.close()

    print("Done.")


if __name__ == "__main__":
    main()
