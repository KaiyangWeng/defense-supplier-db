# Defense Manufacturing Supplier-Matching Database

A MySQL database and Streamlit web app that matches small Massachusetts machine shops to Department of Defense (DoD) contract opportunities they are qualified for, and analyzes where DoD manufacturing money goes in New England.

*Team project (7 members) for CS 3200 Introduction to Databases, Northeastern University, Fall 2026.*

## Highlights

- **Real federal data**: DoD contract awards (FY2022–FY2026) from USAspending.gov, contract opportunities and entity registrations from SAM.gov, and Census NAICS codes, combined with reproducible mock shop data
- **19-table relational schema** designed from an EER diagram; every row is labeled REAL or MOCK, enforced by CHECK constraints
- **Supplier matching**: a `match_shops` stored procedure matches shops to opportunities based on certifications and manufacturing capabilities
- **Spending analysis**: six SQL queries on supplier concentration, sole-source dependencies, and categories with no qualified supplier
- **Business rules in the database**: an ITAR trigger that enforces export-control rules on bids
- **Web app**: a four-page Streamlit app (spending dashboard, two-way matching, live bid form) that connects as a limited-privilege MySQL user

## Tech Stack

MySQL 8 · SQL (stored procedures, triggers) · Python · Streamlit · MySQL Workbench · Git/GitHub

## My Contributions (Kaiyang Weng)

- Collected contract opportunity and entity registration data from the SAM.gov API
- Cleaned raw government data and prepared it for loading
- Wrote all six deliverable SQL queries (7.1–7.6) and compiled the queries-and-output report

The full team is listed at the bottom.

## Scope

Finalized on 2026-11-18 (issue #6). The evidence behind each choice is in `docs/DATA_CLEANING.md`.

| Dimension           | Decision                                                                                                           |
| ------------------- | ------------------------------------------------------------------------------------------------------------------ |
| **Real award data** | DoD contracts to recipients located in **New England** (CT, MA, ME, NH, RI, VT), by recipient location             |
| **Shop matching**   | **Massachusetts** shops (mock data)                                                                                |
| **Time**            | FY2022–FY2026. Spending is measured from transaction action dates, because award-level totals are lifetime values. |
| **Agency**          | Department of Defense, all sub-agencies (Army, Navy, Air Force, DLA, and others)                                   |
| **Award types**     | Definitive contracts, purchase orders, delivery orders, BPA calls (IDV parent vehicles excluded)                   |

**NAICS codes (2022 NAICS):**

| Code   | Title                                                      | Why it's in scope                          |
| ------ | ---------------------------------------------------------- | ------------------------------------------ |
| 332710 | Machine Shops                                              | Anchor code: small CNC job shops           |
| 332721 | Precision Turned Product Manufacturing                     | Closest neighbor to machine shops          |
| 332722 | Bolt, Nut, Screw, Rivet, and Washer Manufacturing          | Large DLA spare-parts spending             |
| 336412 | Aircraft Engine and Engine Parts Manufacturing             | Where most DoD machining money goes        |
| 336413 | Other Aircraft Parts and Auxiliary Equipment Manufacturing | Airframe parts made by precision suppliers |

**Considered and excluded:** 333514 (dies, tools, jigs, fixtures), 332813 (electroplating, anodizing), and 333511 (industrial molds). Each had too little DoD spending, even across New England. Finishing processes such as anodizing are modeled as shop **capabilities** instead, because NAICS classifies a shop by the product it makes, not by its finishing steps.

**Why New England and not just Massachusetts:** in Massachusetts alone, Precision Turned Products had only 7 vendors over five years, too few for a meaningful concentration analysis. Across New England it has 24, and Machine Shops grows from about 30 to 63 vendors. The proposal already allowed this expansion.

## Data sources: real vs. mock

| Source                                          | Type     | What it provides                                                            |
| ----------------------------------------------- | -------- | --------------------------------------------------------------------------- |
| [USAspending.gov](https://www.usaspending.gov/) | Real     | Historical DoD contract awards                                              |
| [SAM.gov](https://sam.gov/)                     | Real     | Contract opportunities and entity registrations (CAGE codes, business size) |
| [Census NAICS](https://www.census.gov/naics/)   | Real     | Industry code reference table                                               |
| `etl/generate_mock.py`                          | **Mock** | Shop capabilities, certifications, and bids (seeded, so it is reproducible) |

Every row has a `data_source` column with one of two values: `REAL` (USAspending, SAM.gov, Census) or `MOCK` (generated). A table that holds only one kind of data is locked to that value by a CHECK constraint, so mock rows can never be labeled real. Only `company` and `company_naics` hold both. Mock companies use obviously fictional names, and mock certifications or bids are never attached to real companies.

## Schema (19 tables)

Defined in `sql/schema.sql`. The EER diagram is in [`docs/eer_diagram.png`](docs/eer_diagram.png) (Workbench model: `docs/eer_diagram.mwb`).

| Group     | Table                                | Data        | What it holds                                                                         |
| --------- | ------------------------------------ | ----------- | ------------------------------------------------------------------------------------- |
| Reference | `naics_code`                         | REAL        | 2022 NAICS industry codes (Census), as a hierarchy                                    |
|           | `psc`                                | REAL        | Product or Service Codes (what was bought)                                            |
|           | `agency`                             | REAL        | DoD sub-agencies (Army, Navy, Air Force, DLA, ...)                                    |
|           | `contracting_office`                 | REAL        | Offices that awarded the contracts                                                    |
|           | `certification`                      | MOCK        | Certifications a shop can hold (AS9100, ISO 9001, ITAR registration, CMMC, Nadcap)    |
|           | `capability`                         | MOCK        | Manufacturing processes (5-axis milling, CNC turning, anodizing, CMM inspection, ...) |
| Companies | `company`                            | REAL + MOCK | Real award recipients and mock Massachusetts shops                                    |
|           | `company_sam`                        | REAL        | SAM.gov registration details for real companies                                       |
|           | `company_naics`                      | REAL + MOCK | NAICS codes each company is registered under                                          |
|           | `company_certification`              | MOCK        | Certifications each shop holds, with issue and expiry dates                           |
|           | `company_capability`                 | MOCK        | Capabilities each shop has, with limits (tolerance, part size)                        |
| Spending  | `contract_award`                     | REAL        | DoD contract awards (USAspending)                                                     |
|           | `award_transaction`                  | REAL        | Individual obligations on each award, FY2022–FY2026; all spending is summed from here |
|           | `subaward`                           | REAL        | Subcontracts received by New England companies under DoD prime contracts              |
| Matching  | `opportunity`                        | REAL        | Contract opportunities (SAM.gov)                                                      |
|           | `opportunity_cert_requirement`       | MOCK        | Certifications each opportunity requires                                              |
|           | `opportunity_capability_requirement` | MOCK        | Capabilities each opportunity requires                                                |
|           | `opportunity_itar`                   | MOCK        | ITAR flag, kept in its own table so real opportunity rows never carry a fake value    |
|           | `bid`                                | MOCK        | Shop bids on opportunities and their outcomes                                         |

## Deliverables

- [`docs/group17_queries_and_output.pdf`](docs/group17_queries_and_output.pdf): the six queries (7.1–7.6), each with its question, SQL, output and finding, plus the `match_shops` call and the ITAR trigger tests
- `sql/queries.sql`, `sql/procedures.sql`: the queries, the procedure and the trigger as runnable SQL

## Setup

**New to the project? Follow the step-by-step guide in [`docs/SETUP.md`](docs/SETUP.md)** (Mac and Windows, with fixes for common errors). Short version:

Requirements: MySQL 8, Python 3, and (only for SAM.gov work) a free SAM.gov API key.

1. Clone the repo and copy the environment template:
   ```bash
   cp .env.example .env
   ```
2. Fill in `SAM_API_KEY` and your MySQL credentials in `.env`. Never commit this file.
3. Create a Python virtual environment and install the dependencies (`.venv` is gitignored):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
4. Install MySQL 8 and MySQL Workbench, then check that Python can connect using your `.env` settings:
   ```bash
   python etl/check_db.py
   ```
   Add `--create` to create the empty project database if it doesn't exist yet.

## Run order

The cleaned CSVs in `data/processed/` are committed, except the two largest (`contract_award.csv` and `award_transaction.csv`). Download `processed_2026-11-21.zip` from Release [`data-processed-2026-11-21`](https://github.com/KaiyangWeng/defense-supplier-db/releases/tag/data-processed-2026-11-21) and put those two files in `data/processed/`. Then:

1. `sql/schema.sql`: create the database and the 19 tables
2. `python etl/load.py`: load the real **and** mock CSVs
3. `sql/procedures.sql`: create the `match_shops` procedure and the ITAR trigger
4. `sql/queries.sql`: run the six deliverable queries

**Optional, only needed to rebuild the CSVs:**

- `etl/download_*.py`: fetch raw data into `data/raw/`. The USAspending data comes from a manual Advanced Search download; the exact settings are in `docs/DATA_CLEANING.md`.
- `etl/clean_*.py`: clean and transform into `data/processed/`
- `etl/generate_mock.py`: regenerate the mock CSVs (fixed seed, so the output is identical)

## Web app

A Streamlit app in `app/` puts the database behind four pages: a spending
dashboard (queries 7.2–7.4), contract-to-shops matching (`match_shops`),
shop-to-contracts matching with one-requirement gaps, and a bid form that
runs the ITAR trigger live (test mode rolls the bid back).

1. Load the database first (see _Run order_ above).
2. Create the app's limited MySQL user once: edit the password in
   `sql/app_user.sql`, run `mysql -u root -p < sql/app_user.sql`, and set
   `APP_DB_USER` / `APP_DB_PASSWORD` in `.env`.
3. `pip install -r requirements.txt`
4. `streamlit run app/Home.py`, then open http://localhost:8501

Shops, certifications, requirements and bids are mock data; spending and
contract notices are real (USAspending.gov, SAM.gov).

## Repository structure

```
sql/        schema, stored procedures/triggers, deliverable queries
etl/        download, clean, load, and mock-data scripts
data/       raw/ (gitignored) and processed/
docs/       DATA_CLEANING.md, EER diagram
```

## Documentation

- `docs/2026-11-18_scope_and_data.md`: **start here** — plain-language briefing on how the scope was chosen and what data we pulled
- `docs/DATA_CLEANING.md`: data cleaning decisions (dropped rows, deduplication, missing values)

## Team

Sijing Deng, Rohan Parikh, Hudson Hinckley, Myat Hay Thi Ko, Kaiyang (Kai) Weng, Yoni Becker, Thomas (Tom) Byass
