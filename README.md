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
- Wrote the deliverable SQL queries and compiled the queries-and-output report

The full team is listed at the bottom.
