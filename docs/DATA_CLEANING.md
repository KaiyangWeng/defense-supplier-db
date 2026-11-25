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

## Mock data (synthetic, not real)

### 2026-11-24: Mock shops, certifications, capabilities, requirements (issue #19)
- **Why mock:** the public SAM.gov API has no field for an opportunity's required certifications or capabilities (see the SAM.gov entry above), and there is no public data on what small shops are certified for or bid on.
- **Script:** `etl/generate_mock.py` (run from the repo root). It reads `opportunity.csv`, `company.csv` and `company_sam.csv` but never modifies them, and writes one CSV per mock table to `data/processed/`. `etl/load.py` loads them.
- **Reproducible:** `random.seed(42)` and a fixed "as of" date of **2026-11-21** (the opportunity download date). "Unexpired" means `expires_date >= 2026-11-21`. Two runs produce byte-identical files.
- **Every row has `data_source = 'MOCK'`.** Mock shops use fake UEIs `MOCK00000001`–`MOCK00000080`, which cannot match a real 12-character SAM UEI. Their invented names are checked against every company and parent name in `company.csv` and `company_sam.csv`. Certifications, capabilities and bids are attached to mock shops only. Mock shops have no CAGE code.

| File | Rows | Contents |
|---|---|---|
| `certification.csv` | 7 | AS9100, ISO9001, ITAR_REG, CMMC_L1, CMMC_L2, NADCAP_HT, NADCAP_CP, with issuing body and typical validity |
| `capability.csv` | 14 | Machining (3/5-axis milling, CNC and Swiss turning, wire/sinker EDM, grinding, waterjet, thread rolling), finishing (anodizing, passivation, heat treat), CMM inspection, electron-beam welding |
| `company_mock.csv` | 80 | Fictional Massachusetts shops; same columns as `company.csv`. Town and ZIP are sampled from real MA town/ZIP pairs in `company.csv` (towns only, never a street or company). |
| `company_naics_mock.csv` | 121 | 1–2 of our 5 NAICS codes per shop, all small businesses |
| `company_certification.csv` | 205 | 1–5 per shop, with `issued_date` and `expires_date`; **31 (15%) are expired** |
| `company_capability.csv` | 331 | With `max_part_size_in` and `tolerance_in` (tolerance blank for finishing and inspection) |
| `opportunity_cert_requirement.csv` | 118 | Required certifications for 60 real open, biddable opportunities |
| `opportunity_capability_requirement.csv` | 122 | Required capabilities for the same 60 |
| `opportunity_itar.csv` | 60 | `is_itar_controlled` for those 60 (15 are ITAR). Kept out of `opportunity.csv` so real rows are never mixed with mock values. |
| `bid.csv` | — | Not generated yet: the bid generator is in progress (#19) |

**Modeling assumptions** (simplified; fine for mock data, but say so if asked):
- Shops follow five profiles with weights: general job shop 30, aerospace 5-axis 20, Swiss turning 12, fastener 10, engine parts 8. The profile decides likely capabilities, NAICS codes and certifications.
- Validity: AS9100, ISO 9001 and CMMC Level 2 last 36 months; ITAR registration, CMMC Level 1 and Nadcap 12 months. Real Nadcap cycles can be 12–24 months.
- AS9100 is built on ISO 9001, so every AS9100 shop also holds an ISO9001 row with the same dates. A CMMC Level 2 shop also holds a Level 1 row. Matching is a literal comparison of codes, so a requirement for ISO9001 is met only by an ISO9001 row.
- Requirements: 60 open, biddable opportunities (12 for 332710, all 6 for 332721, 15 for 332722, 12 for 336412, 15 for 336413). Each requires one quality certification (always AS9100 for 3364xx), sometimes CMMC or Nadcap, plus 1–3 capabilities typical of its NAICS code. ITAR-controlled opportunities always require ITAR_REG.

**Edge cases (checked by the script on every run):**
- 31 expired certifications. 80 shop–opportunity pairs would qualify except for an expired certification.
- Many partial matches: shops meeting some but not all requirements.
- **19 of 60 opportunities have zero qualified shops.** Two are planted: they require electron-beam welding, which no mock shop has. The other 17 come from rare combinations (for example AS9100 + Nadcap + three capabilities).
- 41 opportunities have at least one qualified shop. 11 of the 15 ITAR opportunities do, which gives the ITAR trigger demo a shop that is allowed to bid.

**Caution for the presentation:** which opportunities have no qualified shop, and which requirement blocks them (query 7.5), depends on the profile weights and probabilities chosen above. For example, many 332722 fastener opportunities go unmatched only because fastener shops are 10% of the mock shops. These results demonstrate the database, not real supplier gaps. Real-world findings must come from the USAspending and SAM.gov tables.
