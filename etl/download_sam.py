"""Download SAM.gov data through the official public API (issue #10).

Two kinds of data:
  1. Contract OPPORTUNITIES (default)
  2. ENTITY registrations, through the Entity Management API's extract mode

Opportunities API (docs: https://open.gsa.gov/api/get-opportunities-public-api/):
  - endpoint https://api.sam.gov/opportunities/v2/search
  - postedFrom / postedTo are required, format MM/dd/yyyy, at most 1 year apart
  - at most 1,000 records per request (limit), paged with offset
  - requests per day are limited by account role, so this script makes as few
    requests as possible: one query per NAICS code, plus extra pages only if needed

The API key is read from .env (SAM_API_KEY) and is never printed or saved.
SAM.gov terms: use the official API only (no scraping), never share your key.

Entity Management API (docs: https://open.gsa.gov/api/entity-api/):
  - a personal key for a non-federal user with no SAM role gets 10 requests/day
  - normal queries return only 10 records per page, far too slow for us
  - extract mode (format=json) returns ONE file with up to 1,000,000 records, in
    2 requests: one to ask for the file, one to download it when it is ready
  - we ask for every registered entity in the 6 New England states and keep only
    our companies when cleaning (etl/clean_sam.py)

Output (gitignored, raw data):
    data/raw/sam/opportunities_<naics>.json   one file per NAICS code
    data/raw/sam/entity_extract_url.txt       download link for the entity file (no key)
    data/raw/sam/entities_new_england.*       the entity file

Usage (from the repo root):
    python etl/download_sam.py                       # opportunities, all 5 NAICS
    python etl/download_sam.py --naics 332710        # opportunities, one code
    python etl/download_sam.py --entities request    # entities step 1 (1 request)
    python etl/download_sam.py --entities fetch      # entities step 2 (1 request), wait a while after step 1
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

API_URL = "https://api.sam.gov/opportunities/v2/search"
ENTITY_URL = "https://api.sam.gov/entity-information/v3/entities"
NEW_ENGLAND = ["MA", "CT", "RI", "NH", "VT", "ME"]
EXTRACT_URL_FILE = Path("data/raw/sam/entity_extract_url.txt")
OUT_DIR = Path("data/raw/sam")
NAICS_CODES = ["332710", "332721", "332722", "336412", "336413"]
PAGE_SIZE = 1000          # API maximum
PAUSE_SECONDS = 3         # be polite between requests
MAX_PAGES_PER_CODE = 5    # safety stop so a mistake can't burn the daily limit


def get_api_key() -> str:
    load_dotenv()
    key = os.getenv("SAM_API_KEY", "").strip()
    if not key:
        sys.exit("ERROR: SAM_API_KEY is missing. Put it in .env as SAM_API_KEY=your_key")
    return key


def fetch_page(key: str, naics: str, posted_from: str, posted_to: str, offset: int) -> dict:
    params = {
        "api_key": key,
        "postedFrom": posted_from,
        "postedTo": posted_to,
        "ncode": naics,
        "limit": PAGE_SIZE,
        "offset": offset,
    }
    response = requests.get(API_URL, params=params, timeout=60)
    if response.status_code == 429:
        sys.exit("STOP: SAM.gov says the daily request limit is reached (HTTP 429). Try again tomorrow.")
    if response.status_code == 404:
        return {"totalRecords": 0, "opportunitiesData": []}  # the API uses 404 for "no data found"
    if response.status_code != 200:
        # Never print the request URL: it contains the key.
        sys.exit(f"STOP: HTTP {response.status_code} for NAICS {naics}: {response.text[:300]}")
    return response.json()


def download_naics(key: str, naics: str, posted_from: str, posted_to: str, counter: list[int]) -> None:
    # The API's offset is a PAGE index (0, 1, 2, ...), not a record count.
    records: dict[str, dict] = {}
    total = 0
    for page in range(MAX_PAGES_PER_CODE):
        if counter[0] > 0:
            time.sleep(PAUSE_SECONDS)
        data = fetch_page(key, naics, posted_from, posted_to, offset=page)
        counter[0] += 1
        total = data.get("totalRecords", 0)
        batch = data.get("opportunitiesData") or []
        new = 0
        for record in batch:
            notice_id = record.get("noticeId")
            if notice_id and notice_id not in records:
                records[notice_id] = record
                new += 1
        print(f"  {naics}: page {page + 1}, got {len(batch):,} ({new:,} new), total available {total:,}")
        if len(records) >= total or not batch or new == 0:
            break
    if len(records) < total:
        print(f"  WARNING: {total - len(records):,} of {total:,} records not downloaded for {naics}")
    records = list(records.values())

    out = {
        "source": API_URL,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "query": {"ncode": naics, "postedFrom": posted_from, "postedTo": posted_to},  # no key
        "total_records": total,
        "records": records,
    }
    path = OUT_DIR / f"opportunities_{naics}.json"
    path.write_text(json.dumps(out, indent=1))
    print(f"  saved {len(records):,} records -> {path}")


def request_entity_extract(key: str) -> None:
    """Step 1: ask SAM.gov to build one file with every registered entity in New England."""
    params = {
        "api_key": key,
        "physicalAddressProvinceOrStateCode": "~".join(NEW_ENGLAND),  # ~ means OR
        "includeSections": "entityRegistration,coreData,assertions",
        "format": "JSON",
    }
    response = requests.get(ENTITY_URL, params=params, timeout=120)
    if response.status_code == 429:
        sys.exit("STOP: daily request limit reached (HTTP 429). Try again tomorrow.")
    text = response.text
    match = re.search(r"https://[^\s\"']*REPLACE_WITH_API_KEY[^\s\"']*", text)
    if response.status_code != 200 or not match:
        sys.exit(f"STOP: HTTP {response.status_code}, no download link found. Response:\n{text[:800]}")
    EXTRACT_URL_FILE.write_text(match.group(0))  # the link has a placeholder, not the key
    print("Extract requested. Download link saved to", EXTRACT_URL_FILE)
    print("Large files take time to build. Wait 15-30 minutes, then run:")
    print("    python etl/download_sam.py --entities fetch")


def fetch_entity_extract(key: str) -> None:
    """Step 2: download the file built in step 1."""
    if not EXTRACT_URL_FILE.exists():
        sys.exit("No download link yet. Run: python etl/download_sam.py --entities request")
    url = EXTRACT_URL_FILE.read_text().strip().replace("REPLACE_WITH_API_KEY", key)
    response = requests.get(url, timeout=600)
    body = response.content
    if response.status_code != 200 or b"not generated yet" in body[:500].lower() or b"in progress" in body[:500].lower():
        print(f"HTTP {response.status_code}: {body[:400].decode('utf-8', 'replace')}")
        sys.exit("The file is not ready (or the link expired). Wait and run --entities fetch again.")
    if body[:2] == b"PK":
        out = OUT_DIR / "entities_new_england.zip"
    elif body[:2] == b"\x1f\x8b":
        out = OUT_DIR / "entities_new_england.json.gz"
    else:
        out = OUT_DIR / "entities_new_england.json"
    out.write_bytes(body)
    print(f"Saved {len(body) / 1e6:,.1f} MB -> {out}")
    print("Next: python etl/clean_sam.py")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--naics", nargs="*", default=NAICS_CODES, help="NAICS codes to download")
    parser.add_argument("--entities", choices=["request", "fetch"], help="entity extract: step 1 or step 2")
    args = parser.parse_args()

    key = get_api_key()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.entities == "request":
        request_entity_extract(key)
        return
    if args.entities == "fetch":
        fetch_entity_extract(key)
        return

    # The API allows at most 1 year between postedFrom and postedTo.
    today = date.today()
    posted_to = today.strftime("%m/%d/%Y")
    posted_from = (today - timedelta(days=364)).strftime("%m/%d/%Y")
    print(f"Opportunities posted {posted_from} to {posted_to}, NAICS {', '.join(args.naics)}")

    counter = [0]
    for naics in args.naics:
        download_naics(key, naics, posted_from, posted_to, counter)
    print(f"\nDone. API requests used: {counter[0]}")


if __name__ == "__main__":
    main()
