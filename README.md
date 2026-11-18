# Defense Manufacturing Supplier-Matching Database

Group 17 project for **CS3200 Introduction to Databases** (Prof. Rachlin, Northeastern University).

A MySQL database that:

1. **Matches** small Massachusetts machine shops to open Department of Defense (DoD) solicitations they are actually qualified for, based on active certifications and manufacturing capabilities.
2. **Analyzes** where DoD manufacturing money goes: supplier concentration, sole-source dependencies, and categories with no qualified supplier.

> **Status:** early setup. The schema, ETL scripts, and queries are not written yet. This README will be updated as each piece lands.

## Scope

- **Region:** Massachusetts (possibly New England later)
- **Time:** last 5 fiscal years
- **Industries:** NAICS 332710 (Machine Shops) plus 5–8 related precision manufacturing codes
- **Agencies:** Army, Navy, Air Force, Defense Logistics Agency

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

Requirements: MySQL 8, Python 3, and a free SAM.gov API key.

1. Clone the repo and copy the environment template:
   ```bash
   cp .env.example .env
   ```
2. Fill in `SAM_API_KEY` and your MySQL credentials in `.env`. Never commit this file.
3. Install Python dependencies (a `requirements.txt` will be added with the ETL scripts).

## Run order (planned)

1. `sql/schema.sql`: create the tables
2. `etl/download_*.py`: fetch raw data into `data/raw/`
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

- `docs/DATA_CLEANING.md`: data cleaning decisions (dropped rows, deduplication, missing values)
- `docs/AI_USAGE.md`: how AI tools were used, as the course requires

## Team

Sijing Deng, Rohan Parikh, Hudson Hinckley, Myat Hay Thi Ko, Kaiyang (Kai) Weng, Yoni Becker, Thomas (Tom) Byass
