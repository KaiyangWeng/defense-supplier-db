"""Check that Python can connect to your local MySQL server using the settings in .env.

Usage (from the repo root, with the virtual environment active):
    python etl/check_db.py            # connect and report what it finds
    python etl/check_db.py --create   # also create the project database if it doesn't exist

Reads DB_HOST, DB_USER, DB_PASSWORD, and DB_NAME from .env. Never put credentials in code.
"""

from __future__ import annotations

import argparse
import os
import sys

import mysql.connector
from dotenv import load_dotenv

REQUIRED_SETTINGS = ["DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME"]


def read_settings() -> dict[str, str]:
    """Load .env and return the database settings, stopping if any are missing."""
    load_dotenv()
    settings = {name: os.getenv(name, "") for name in REQUIRED_SETTINGS}
    missing = [name for name, value in settings.items() if not value]
    if missing:
        sys.exit(f"Missing in .env: {', '.join(missing)}. Copy them from .env.example and fill them in.")
    return settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the MySQL connection settings in .env.")
    parser.add_argument("--create", action="store_true", help="create the project database if it doesn't exist")
    args = parser.parse_args()

    settings = read_settings()
    try:
        connection = mysql.connector.connect(
            host=settings["DB_HOST"],
            user=settings["DB_USER"],
            password=settings["DB_PASSWORD"],
        )
    except mysql.connector.Error as error:
        sys.exit(f"Could not connect to MySQL at {settings['DB_HOST']} as {settings['DB_USER']}: {error}")

    cursor = connection.cursor()
    cursor.execute("SELECT VERSION()")
    print(f"Connected to MySQL {cursor.fetchone()[0]} at {settings['DB_HOST']} as {settings['DB_USER']}")

    cursor.execute("SHOW DATABASES LIKE %s", (settings["DB_NAME"],))
    exists = cursor.fetchone() is not None
    if exists:
        print(f"Database '{settings['DB_NAME']}' exists.")
    elif args.create:
        cursor.execute(f"CREATE DATABASE `{settings['DB_NAME']}` CHARACTER SET utf8mb4")
        print(f"Created database '{settings['DB_NAME']}'.")
    else:
        print(f"Database '{settings['DB_NAME']}' does not exist yet. Run again with --create to create it.")

    cursor.close()
    connection.close()


if __name__ == "__main__":
    main()
