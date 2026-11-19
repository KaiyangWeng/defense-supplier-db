# Defense Manufacturing Supplier-Matching Database

Group 17 project for **CS3200 Introduction to Databases** (Prof. Rachlin, Northeastern University).

A MySQL database that:

1. **Matches** small Massachusetts machine shops to open Department of Defense (DoD) solicitations they are actually qualified for, based on active certifications and manufacturing capabilities.
2. **Analyzes** where DoD manufacturing money goes: supplier concentration, sole-source dependencies, and categories with no qualified supplier.

> **Status:** scope finalized and real award data downloaded. The schema, load scripts, and queries are not written yet. This README will be updated as each piece lands.

## Scope

Finalized on 2026-11-18 (issue #6). The evidence behind each choice is in `docs/DATA_CLEANING.md`.

| Dimension | Decision |
|---|---|
| **Real award data** | DoD contracts to recipients located in **New England** (CT, MA, ME, NH, RI, VT), by recipient location |
| **Shop matching** | **Massachusetts** shops (mock data) |
| **Time** | FY2022–FY2026. Spending is measured from transaction action dates, because award-level totals are lifetime values. |
| **Agency** | Department of Defense, all sub-agencies (Army, Navy, Air Force, DLA, and others) |
| **Award types** | Definitive contracts, purchase orders, delivery orders, BPA calls (IDV parent vehicles excluded) |

**NAICS codes (2022 NAICS):**

| Code | Title | Why it's in scope |
|---|---|---|
| 332710 | Machine Shops | Anchor code: small CNC job shops |
| 332721 | Precision Turned Product Manufacturing | Closest neighbor to machine shops |
| 332722 | Bolt, Nut, Screw, Rivet, and Washer Manufacturing | Large DLA spare-parts spending |
| 336412 | Aircraft Engine and Engine Parts Manufacturing | Where most DoD machining money goes |
| 336413 | Other Aircraft Parts and Auxiliary Equipment Manufacturing | Airframe parts made by precision suppliers |

**Considered and excluded:** 333514 (dies, tools, jigs, fixtures), 332813 (electroplating, anodizing), and 333511 (industrial molds). Each had too little DoD spending, even across New England. Finishing processes such as anodizing are modeled as shop **capabilities** instead, because NAICS classifies a shop by the product it makes, not by its finishing steps.

**Why New England and not just Massachusetts:** in Massachusetts alone, Precision Turned Products had only 7 vendors over five years, too few for a meaningful concentration analysis. Across New England it has 24, and Machine Shops grows from about 30 to 63 vendors. The proposal already allowed this expansion.

## Data sources: real vs. mock

| Source | Type | What it provides |
|---|---|---|
| [USAspending.gov](https://www.usaspending.gov/) | Real | Historical DoD contract awards |
| [SAM.gov](https://sam.gov/) | Real | Contract opportunities and entity registrations (CAGE codes, business size) |
| [Census NAICS](https://www.census.gov/naics/) | Real | Industry code reference table |
| `etl/generate_mock.py` | **Mock** | Shop capabilities, certifications, and bids (seeded, so it is reproducible) |

Every synthetic row is traceable as mock through a `data_source` column (values such as `USASPENDING`, `SAM`, `CENSUS`, `MOCK`). Mock companies use obviously fictional names, and mock certifications or bids are never attached to real companies.

## Schema (planned, about 12 tables)

`naics_code`, `agency`, `company`, `company_naics`, `certification`, `company_certification`, `capability`, `company_capability`, `contract_award`, `opportunity`, `opportunity_requirement`, `bid`

The EER diagram will be at `docs/eer_diagram.png`.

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

## Run order (planned)

1. `sql/schema.sql`: create the tables
2. `etl/download_*.py`: fetch raw data into `data/raw/`. The USAspending data currently comes from a manual Advanced Search download; the exact settings are in `docs/DATA_CLEANING.md`.
3. `etl/clean_*.py`: clean and transform into `data/processed/`
4. `etl/load.py`: load the real data into MySQL
5. `etl/generate_mock.py`: generate and load the mock data
6. `sql/procedures.sql`: create stored procedures and triggers
7. `sql/queries.sql`: run the deliverable queries

## Repository structure

```
sql/        schema, stored procedures/triggers, deliverable queries
etl/        download, clean, load, and mock-data scripts
data/       raw/ (gitignored) and processed/
docs/       DATA_CLEANING.md, AI_USAGE.md, EER diagram
```

## Documentation

- `docs/2026-11-18_scope_and_data.md`: **start here** — plain-language briefing on how the scope was chosen and what data we pulled
- `docs/DATA_CLEANING.md`: data cleaning decisions (dropped rows, deduplication, missing values)
- `docs/AI_USAGE.md`: how AI tools were used, as the course requires

## Team

Sijing Deng, Rohan Parikh, Hudson Hinckley, Myat Hay Thi Ko, Kaiyang (Kai) Weng, Yoni Becker, Thomas (Tom) Byass
