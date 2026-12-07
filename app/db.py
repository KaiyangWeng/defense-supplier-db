"""Database helper for the Streamlit app.

Every page talks to MySQL through these functions, so connection details
live in one place. Credentials come from the repo's .env file
(DB_HOST, DB_USER, DB_PASSWORD, DB_NAME), the same file etl/load.py uses.

Always pass user input as params, never by building the SQL string yourself:
    run_query("SELECT * FROM company WHERE uei = %s", (uei,))
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Sequence

import mysql.connector
import pandas as pd
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env")


def get_connection() -> mysql.connector.MySQLConnection:
    """Open a new connection to the project database."""
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("APP_DB_USER") or os.getenv("DB_USER", "root"),
        password=os.getenv("APP_DB_PASSWORD") or os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "defense_supplier_db"),
    )


def run_query(sql: str, params: Sequence[Any] | None = None) -> pd.DataFrame:
    """Run one SELECT and return its rows as a DataFrame."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(sql, params or ())
        rows = cur.fetchall()
        return pd.DataFrame(rows, columns=cur.column_names)
    finally:
        conn.close()


def call_procedure(name: str, args: Sequence[Any]) -> pd.DataFrame:
    """Call a stored procedure (for example match_shops) and return its first result set."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.callproc(name, args)
        for result in cur.stored_results():
            return pd.DataFrame(result.fetchall(), columns=result.column_names)
        return pd.DataFrame()
    finally:
        conn.close()
