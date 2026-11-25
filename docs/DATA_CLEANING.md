# Data Cleaning Log

This file records where our real data came from, every cleaning decision, and every data-quality issue we found. Real data is messy, and this log is part of the project story.

Entries are newest first within each source. "Retrieved" dates matter because USAspending revises recent records.

---

## U.S. Census Bureau: NAICS reference

### 2026-11-18: Files downloaded
- **Source:** census.gov/naics → Reference Files → Downloadable Files (2022 NAICS)
- **Files:** "2-6 digit 2022 Code File" (all hierarchy levels with titles) and "2022 NAICS Descriptions"
- **Stored as:** `data/raw/naics_2022_codes_2_6_digit.xlsx`, `data/raw/naics_2022_descriptions.xlsx` (gitignored)
- **Why 2022 NAICS:** FY2022–26 federal awards are coded with 2022 NAICS. The Census site announces proposed 2027 updates, which are not yet in effect.
- **Cleaning:** not done yet (issue #11).

---

## USAspending.gov: DoD contract awards

### 2026-11-18: Download settings (New England, the data we use)
- **Tool:** usaspending.gov Advanced Search → Download (manual; the link is temporary, so it is not recorded here)
- **Data selected:** Awards, Transactions, Sub-awards
- **Fiscal years:** FY2022–FY2026
- **Award types:** BPA Calls, Purchase Orders, Delivery Orders, Definitive Contracts (Contract IDVs excluded, to avoid double-counting money that also appears in the orders placed under them)
- **Awarding agency:** Department of Defense (all sub-agencies)
- **Recipient location:** CT, MA, ME, NH, RI, VT
- **NAICS (5):** 332710, 332721, 332722, 336412, 336413
- **Delivered file:** `PrimeAwardTransactionsAndSubawards_2026-11-18_H20M26S15061198.zip`, unzipped to `data/raw/usaspending_ne_dod_fy22-26/` (gitignored, about 1.1 GB unzipped)
  - `Contracts_PrimeAwardSummaries_…csv` (507 MB)
  - `Contracts_PrimeTransactions_…csv` (605 MB)
  - `Contracts_Subawards_…csv` (7.8 MB)
- **Shared copy:** attached to the GitHub Release `data-2026-11-18` (with the two NAICS files), since raw data is not committed to the repo.
- The first `curl` download was cut off at 77%; it was resumed with `curl -C -` and verified with `unzip -t` (no errors).

An earlier Massachusetts-only download (8 NAICS codes, awards and subawards) was superseded by this one and is not used.

### 2026-11-18: Row counts do not match the download dialog
| File | Download dialog | Rows in file | Note |
|---|---|---|---|
| Awards | 258,899 | 258,899 | Exact match |
| Transactions | 294,072 | 292,749 | 1,323 fewer |
| Subawards | 59,033 | 5,995 | About 10× fewer |

The download status API reported 557,643 total rows, which matches the files, so the dialog's counts were the outlier. Subaward rows are spread evenly over FY2022–26 (1,034–1,290 per year), so the gap is not caused by date filtering.

**Explanation (confirmed 2026-11-19):** in the subaward file, the recipient-location filter applies to the *subcontractor's* location. All 497 subrecipients are in New England, while the prime contractors are spread across the country (top prime states by subaward rows: CT 1,481; NY 945; TX 771; AZ 647; IN 347; MA 278; FL 271; MO 235; CA 211; NH 210). So the file means "New England companies receiving subcontracts on DoD prime contracts in our NAICS codes, with primes anywhere in the U.S." That is the set we want for studying small New England suppliers. It also explains the gap: the dialog count most likely covered a different set of subawards.

**Decision:** use the files as delivered.

### 2026-11-18: Award-level totals are lifetime values
`total_obligated_amount` in the awards file covers a contract's whole life, including years before FY2022. Example: award N0001918C1021 (awarded FY2018) appears because it had FY2022–26 activity, but its total includes earlier obligations.

| NAICS | Lifetime award totals | FY2022–26 transactions | Overstatement |
|---|---|---|---|
| 332710 | $74,276,687 | $25,087,110 | 3.0× |
| 332721 | $2,836,206 | $2,544,467 | 1.1× |
| 332722 | $770,457,975 | $750,805,425 | 1.03× |
| 336412 | $63,498,914,701 | $35,642,894,848 | 1.8× |
| 336413 | $17,167,993,999 | $12,365,641,126 | 1.4× |

**Decision:** all spending figures come from the transactions file: sum `federal_action_obligation` where `action_date_fiscal_year` is 2022–2026. The awards file is used for contract details only.

### 2026-11-18: NAICS and PSC can disagree
The NAICS code on an award is the contracting officer's industry classification for the solicitation; the Product or Service Code (PSC) describes what was bought. Example: award FA810921C0001 to PTC Inc. ($95.1M obligated) is coded NAICS 336413 (Other Aircraft Parts) but PSC 7A21 (business application software).

Share of FY2022–26 obligations under service PSCs (starting with a letter) or IT PSCs (starting with 7):

| NAICS | Service PSC share | IT PSC share |
|---|---|---|
| 332710 | 18.6% | 0.1% |
| 332721 | 0.3% | 0.0% |
| 332722 | 0.0% | 0.0% |
| 336412 | 6.3% | 0.0% |
| 336413 | **47.7%** | 1.1% |

**Decision:** keep all rows and store PSC with each award, so queries can show results with and without service/IT PSCs. Dropping almost half of 336413's money is a decision for the analysis step, made openly, not in the ETL.

### 2026-11-18: Negative and zero obligations (deobligations)
Some recipients have negative totals (for example −$5,270 and −$7,001 in the Massachusetts machine-shop and precision-turned searches). Negative amounts are deobligations: money taken back from a contract.

**Decision:** keep them in dollar totals (they are real), but count a recipient as an active supplier only if its FY2022–26 total is positive.

### 2026-11-18: Same company under several names or IDs
Raytheon Company appeared twice in the Massachusetts machine-shop recipient list, most likely as two registrations (two UEIs).

**Decision:** count recipients by `recipient_uei`, not by name. Parent-company grouping (`recipient_parent_uei`) can be added for concentration analysis if needed.

### 2026-11-18: Vendors whose names don't match the NAICS code
Some recipients under manufacturing codes do not sound like manufacturers, for example Clean Harbors Environmental Services and Atrenne Computing Solutions under 332710, and Noble Supply & Logistics (about $349M of Massachusetts 332722 spending, largely DLA delivery orders). RTX Corporation is the top 332722 recipient across New England (49%), which is also unexpected for a fastener code.

**Decision:** not cleaned yet. To be checked against SAM.gov entity data (issue #10) before presenting any of these as manufacturers.

### 2026-11-18: NAICS codes dropped for low volume
Checked in Advanced Search (DoD, FY2022–26, contracts). Retrieved 2026-11-18.

| NAICS | Massachusetts | New England | Decision |
|---|---|---|---|
| 333514 Special Die and Tool, Jig, Fixture | $0 (no awards) | $43,426 | Dropped |
| 332813 Electroplating, Anodizing | $103,440 | $241,136 | Dropped |
| 333511 Industrial Mold | $402,930 | $416,639 | Dropped |

Finishing codes (332811/332812/332813) describe services done "for the trade"; a shop that also finishes its own parts is classified by the product it makes. Finishing is therefore modeled as a capability, not a NAICS code.

### 2026-11-18: Scope-check results (New England, FY2022–26 transactions)
Produced by `etl/explore_usaspending.py`; saved summary in `data/processed/scope_check_naics_summary.csv`.

| NAICS | Obligations | Awards | Recipients (positive total) | Top-3 share | Top recipient |
|---|---|---|---|---|---|
| 336412 | $35,642,894,848 | 9,796 | 93 | 99.3% | RTX Corporation (77.0%) |
| 336413 | $12,365,641,126 | 31,107 | 197 | 86.0% | RTX Corporation (43.7%) |
| 332722 | $750,805,425 | 217,610 | 173 | 96.2% | RTX Corporation (49.2%) |
| 332710 | $25,087,110 | 217 | 63 | 53.3% | Coronet Machinery Corp. (23.5%) |
| 332721 | $2,544,467 | 173 | 24 | 68.6% | B S T Systems, Inc. (34.5%) |

Massachusetts-only comparison (Advanced Search, retrieved 2026-11-18): 332710 had 122 awards and about 30 recipients; 332721 had 108 awards and only 8 recipients. That is why the award data scope was widened to New England.

Business size (contracting officer's determination) has two values: `SMALL BUSINESS` (239,550 transactions, $682,924,003) and `OTHER THAN SMALL BUSINESS` (53,199 transactions, $48,104,048,973).

---

## Cleaned table CSVs (all sources)

### 2026-11-21: Raw files cleaned into one CSV per table (issues #9, #11)
- **Scripts:** `etl/clean_naics.py`, then `etl/clean_usaspending.py` (run from the repo root).
- **Output:** `data/processed/`. Every table has `data_source = 'REAL'`.
- **Large files:** `contract_award.csv` (78 MB) and `award_transaction.csv` (39 MB) are gitignored. Rerun the script, or download all cleaned CSVs from the GitHub Release `data-processed-2026-11-21`.

| Table | Rows | Built from | Notes |
|---|---|---|---|
| `naics_code` | 2,125 | Census code + description files | Full hierarchy with `parent_code` (332710 → 33271 → 3327 → 332 → 31-33). `in_scope = 1` for our 5 codes. |
| `agency` | 7 | Transactions | DoD sub-agencies: Army, Navy, Air Force, DLA, DCMA, SOCOM, DISA |
| `contracting_office` | 197 | Transactions | Each office belongs to one sub-agency |
| `psc` | 274 | Awards + transactions | 43 service PSCs, 11 IT PSCs, flagged with `is_service` and `is_it` |
| `company` | 860 | Transactions + subawards | One row per UEI |
| `contract_award` | 258,903 | Awards (+ 4 rebuilt, see below) | Contract details only, not used for spending totals |
| `award_transaction` | 292,749 | Transactions | All spending numbers come from this table |
| `subaward` | 5,995 | Subawards | Subcontracts received by New England companies |

**NAICS cleaning.** One blank row was dropped (2,126 → 2,125). Codes are kept as text. Sector codes can be ranges (31-33, 44-45, 48-49), so a 3-digit code's parent is the sector whose range contains its first two digits. Every parent code exists in the table. 154 codes have no text in the descriptions file (not investigated yet).

Rows per level: 20 sectors, 96 three-digit, 308 four-digit, 689 five-digit, 1,012 six-digit.

**Companies.** Identified by UEI only, never by name. 24 UEIs have more than one name spelling; we keep the name from the most recent prime transaction. The table includes three groups, which overlap:
- 423 New England prime recipients (from transactions)
- 497 New England subawardees (from subawards)
- 94 "upstream" primes only: companies outside New England whose contracts our subawardees work under. They are needed as foreign keys for `subaward.prime_uei`.

154 companies are both a New England prime recipient and a New England subawardee.

**Awards missing from the awards file.** 8 transactions ($410,424.44, all NAICS 336413) point to 4 awards that are not in the awards file. Dropping them would lose real money and the 336413 total would not match. Instead, we rebuilt a minimal award row for each from its transactions (PIID, recipient, NAICS, PSC, agency, office, dates) and marked it `record_origin = 'transactions_only'`. All other awards have `record_origin = 'awards_file'`.

**Transactions.** No rows outside FY2022-26, no duplicate keys, no blank amounts. 17,351 negative obligations (deobligations) are kept. Business size (the contracting officer's determination) stays on the transaction, because it is recorded per action.

**Subawards.** `subaward_sam_report_id` is unique and never blank, so it can be the primary key. Only 1,912 of 5,995 subawards have a prime contract in our `contract_award` table, because most primes are outside New England. So `prime_award_key` is stored but **cannot be a foreign key**. Subawards link to the prime company through `prime_uei → company`.

**Checks.**
- Foreign keys: 0 broken links for award → company, PSC, agency, office, and subaward → company (both subawardee and prime).
- Totals: FY2022-26 obligations per NAICS, from `award_transaction` joined to `contract_award`, match the scope-check table above for all 5 codes.

| NAICS | Cleaned total |
|---|---|
| 332710 | $25,087,110 |
| 332721 | $2,544,467 |
| 332722 | $750,805,425 |
| 336412 | $35,642,894,848 |
| 336413 | $12,365,641,126 |

**Environment fix.** `etl/explore_usaspending.py` failed on pandas 2.1 (the `include_groups` argument needs pandas 2.2+). `requirements.txt` now asks for `pandas>=2.2` and adds `openpyxl`, which is needed to read the NAICS Excel files.

---

## SAM.gov: opportunities and entities

### 2026-11-21/22: Downloaded and cleaned (issue #10)
- **Scripts:** `etl/download_sam.py` (official SAM.gov APIs, key read from `.env`), `etl/clean_sam.py`.
- **Rate limit:** a personal key for a non-federal user with no SAM role gets 10 requests per day. We used 10 on 11-21 (opportunities) and 2 on 11-22 (entities).
- **Raw files:** `data/raw/sam/` (gitignored). The full New England entity extract is NOT shared: we only keep our own companies, and SAM.gov's terms limit sharing D&B-sourced data in bulk.

**Opportunities** (Opportunities API v2, posted 2025-11-22 to 2026-11-21, one query per NAICS code)
- 4,245 notices downloaded; 84 non-DoD notices dropped; 4,161 kept in `opportunity.csv`.
- The API's `offset` is a page index, not a record count. Our first run used `offset=1000` and got only 1,000 of 2,530 records for 336413; fixed and re-downloaded.
- `is_biddable` = Solicitation or Combined Synopsis/Solicitation (2,478). `is_open` = active and the response deadline is after the run time (767 on 2026-11-21).
- `has_set_aside` excludes "No Set aside used" (875 real set-asides; 749 are total small-business set-asides).
- Point-of-contact names, emails and phones are not stored.
- `agency_code` (2nd part of `fullParentPathCode`) matches our `agency` table with 0 broken links. `psc_code` is NOT a foreign key: 1,617 values are 2-digit product groups (e.g. `59`). `office_code` is NOT a foreign key: 230 don't match, and some are names (e.g. `DLA AVIATION`).
- Place of performance is mostly blank (363 of 4,161; 0 in Massachusetts), so `office_state` is kept for location-based scoring.
- **The public API has no field for required certifications (AS9100, ITAR, CMMC) or capabilities.** `opportunity_requirement` must be mock data.

**Entities** (Entity Management API v3, extract mode: one file of every registered entity in CT, MA, ME, NH, RI, VT)
- Extract: 81,671 entities. Of our 766 New England companies, 713 were found (643 active, 70 inactive). The other 53 have expired or incomplete registrations, or moved.
- `company_sam.csv` (713 rows): registration status, CAGE, legal name, primary NAICS, small-business status for that NAICS, business types, `is_manufacturer`.
- `is_manufacturer` comes from SAM business types ("Manufacturer of Goods"): 309 yes, 404 no. `organizationStructureDesc` was not used because it mixes in legal forms such as "Subchapter S Corporation".
- `company_naics.csv` (3,735 rows): every NAICS code each company registered, with the SBA small-business flag. 4 rows dropped because their codes (333314, 333999, 441228) are not in the 2022 NAICS table, most likely older 2017 codes.
- `small_for_primary_naics` has a value `E` for 19 companies; its meaning is not confirmed yet, so it is kept as is.
- 25 records are sourced from D&B; if their names or addresses are shown, credit D&B.

**Odd vendors from the scope check, now resolved:**
| Vendor | SAM says | Meaning |
|---|---|---|
| Clean Harbors Environmental Services | not a manufacturer, primary NAICS 562211 (hazardous waste) | services firm |
| Atrenne Computing Solutions | manufacturer, primary NAICS 334111 (computers) | manufacturer, but not of machined parts |
| Noble Supply & Logistics | not a manufacturer, primary NAICS 339999 | distributor |
| RTX Corporation | manufacturer, primary NAICS 336412 (aircraft engines) | engine maker winning fastener-coded contracts |

Takeaway: a contract's NAICS code describes what was bought, not what the vendor is. Queries about "manufacturers" should use `company.is_manufacturer` or `company_naics`, not the contract's NAICS alone.


---

## Mock data (synthetic, AI-assisted)

### 2026-11-24: Generated with `etl/generate_mock.py` (issue #19)
**Everything in this section is fake.** Every row has `data_source = 'MOCK'`, and every file is named `mock_*.csv`. No real CSV is edited.

- **Why mock:** the public SAM.gov API has no field for required certifications or capabilities (see the SAM section above), and shop capabilities, certifications and bids aren't public. The matching side of the project needs them, so we generate them.
- **Reproducible:** `random.seed(42)` and a fixed "as of" date of **2026-11-21** (the day of the opportunity snapshot). "Expired" and "open" both mean as of that date. Two runs give byte-identical CSVs.
- **Shops:** 80 fictional Massachusetts machine shops. UEIs are `MOCK00000001`–`MOCK00000080`, which can't collide with a real UEI (the script checks this against `company.csv`). Names are made from invented words, and the script checks them against every real company name we hold. City/zip pairs are real Massachusetts locations taken from `company.csv`. `cage_code` is blank, and `is_ne_prime_recipient = is_ne_subawardee = 0`.
- **Shop types:** each shop is generated as a job shop, an aerospace shop or a specialist (EDM, Swiss turning, finishing or grinding). The type controls which certifications, processes and materials it is likely to have. The type itself is not stored.
- **Reference lists:** 11 certifications (ISO 9001, AS9100D, ITAR registration, CMMC L1–L3, Nadcap HT/CP/NDT, ISO 14001, JCP), 15 capabilities and 11 materials. The standards are real, but which shop "holds" them is fake.
- **Certifications:** 1–5 per shop. Validity periods are approximate: ISO/AS 3 yr, ITAR 1 yr, CMMC L1 1 yr, L2/L3 3 yr, Nadcap 2 yr, JCP 5 yr. Each certificate has a 15% chance of being expired. CMMC certificates are never dated before 2025 (the CMMC program rule took effect Dec 2024). A shop holds at most one CMMC level.
- **Capabilities:** each row has `max_part_size_in` and `tolerance_in` (the tightest tolerance the shop holds, ± inches; blank for finishing processes, where it doesn't apply). Materials are in a separate `company_material` table, so the database stays in 3NF.
- **Requirements:** 120 of the 767 real open, biddable opportunities (`is_open = 1 AND is_biddable = 1`) get mock requirements: 332710: 20, 332721: 6 (all of them), 332722: 30, 336412: 24, 336413: 40. Certification and capability requirements are separate tables. A capability requirement may include `required_tolerance_in`, and a shop meets it only if its own tolerance is at least that tight. **These requirements are not in the real notices.**
- **ITAR:** `mock_opportunity_itar.csv` flags each opportunity that has mock data (10% chance for 3327xx, 30% for 3364xx). Every ITAR opportunity also requires the ITAR registration. The flag is kept out of `opportunity.csv`.
- **Built-in zero-match opportunity:** `011b482ceca74b5ca489452d89dc1520` (NAICS 336412) requires wire EDM at ±0.00005 in. The best any mock shop holds is ±0.0001 in, so no shop qualifies. 17 more opportunities end up with zero qualified shops by chance, which gives query 5 something to analyze.
- **Bids:**
  - **Pending:** 184 bids on open opportunities, from shops that are qualified or meet at least half the requirements. Qualified shops are 3× as likely to bid.
  - **Won/lost:** 304 bids on 111 real closed, biddable opportunities (118 were sampled; 7 ITAR ones had no shop with an active ITAR registration, so they got no bids) whose deadlines fell between 2024-11-21 and 2026-11-21, used as past performance. Bidders are shops registered in that NAICS code.
  - **Winners:** about 65% of these opportunities have one winning mock shop, usually the lowest bid. On the rest, all our shops lost, meaning the award went to someone else.
  - **These bids, wins and losses are fake.** They are attached only to fictional shops and say nothing about who really won these real notices.
- **ITAR rule:** no bid breaks the trigger's rule. A bid on an ITAR opportunity comes only from a shop whose ITAR registration was active on the bid date and stays active through 2026-12-21, so a load in December still passes.
- **Self-check:** the script recomputes the matching (relational division) in Python and refuses to write files unless it finds at least 1 expired certification (22), at least 1 partial match, the designed zero-match opportunity, both won (82) and lost (222) bids, and 0 ITAR violations.
- **Column names** follow the existing CSV conventions and may be renamed once `sql/schema.sql` (#7) is final.
