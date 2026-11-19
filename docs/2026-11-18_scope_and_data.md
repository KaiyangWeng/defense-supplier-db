# Scope and Data Briefing: November 18, 2026

**For:** the whole team. **Read time:** about 10 minutes.
**Written by:** Sijing Deng, with Claude Code (see `docs/AI_USAGE.md`).
**Closes:** issue #6 (Finalize scope). Detailed evidence lives in [`DATA_CLEANING.md`](DATA_CLEANING.md).

---

## TL;DR

- **We picked 5 NAICS codes:** 332710 Machine Shops, 332721 Precision Turned Products, 332722 Bolts/Nuts/Screws, 336412 Aircraft Engines, 336413 Other Aircraft Parts.
- **The real award data now covers New England** (CT, MA, ME, NH, RI, VT), not just Massachusetts. Massachusetts alone was too thin for small-shop codes. **Shop matching stays in Massachusetts.**
- **Time period:** FY2022–FY2026. Spending is measured from **transactions**, because award totals include money from before 2022.
- **We downloaded the real data:** about 259,000 DoD contracts, 293,000 transactions, and 6,000 subcontracts from USAspending.gov, plus the official NAICS code list from the Census Bureau.
- **Early findings look strong** for the presentation (extreme concentration in aircraft engines, small businesses getting a tiny share of dollars). Details below; they still need to be confirmed with our SQL queries.

---

## 1. Words you'll see in this document

| Term | Plain meaning |
|---|---|
| **NAICS code** | A 6-digit government code for an industry. 332710 = Machine Shops. The first digits group related industries: 3327 covers machine shops, turned products, and fasteners. |
| **PSC** (Product or Service Code) | A code for *what was actually bought* in a contract. Can disagree with the NAICS code. |
| **Obligation** | Money the government has legally committed to a contract. This is our main dollar measure. |
| **Deobligation** | A negative obligation: money taken back from a contract. |
| **Award** | One contract (or order). Its totals cover the contract's whole life. |
| **Transaction** | One action on a contract (the original award or a later modification), with its own date and dollar amount. |
| **Subaward** | A subcontract: a prime contractor paying another company to do part of the work. |
| **Prime contractor** | The company that holds the contract directly with DoD. |
| **UEI** | Unique Entity ID: SAM.gov's ID for a company. More reliable than names, which vary in spelling. |
| **DLA** | Defense Logistics Agency: buys spare parts and supplies for the military. |
| **FY** (fiscal year) | The government year, October 1 to September 30. FY2026 ended September 30, 2026. |

---

## 2. How we got to 5 NAICS codes

```mermaid
flowchart TD
    A["~15 codes considered<br/>332710 + its official cross-references<br/>+ aerospace and tooling codes"] --> B["8 codes shortlisted<br/>after reading Census definitions"]
    B --> C["5 codes kept<br/>after checking real DoD spending"]
```

### Step 1: read the official definitions (census.gov/naics)

We started from **332710 Machine Shops** and followed the "cross-references" in its official definition to neighboring codes. For each one we asked:

1. Would a small (5–50 person) CNC shop plausibly do this work?
2. Does it use capabilities our mock shops will have (milling, turning, waterjet, anodizing, inspection)?
3. Is it dominated by giant prime contractors that small shops can't compete with?
4. Does it edge into weapons? (Our safety rules say avoid that.)

| Code | Industry | Result | Reason |
|---|---|---|---|
| 332710 | Machine Shops | ✅ Shortlist | Our anchor: low-volume CNC job work |
| 332721 | Precision Turned Products | ✅ Shortlist | Closest neighbor to machine shops |
| 332722 | Bolts, Nuts, Screws, Rivets, Washers | ✅ Shortlist (borderline) | High-volume production, but DLA buys a lot |
| 333514 | Special Dies, Tools, Jigs, Fixtures | ✅ Shortlist | Tool-and-die shops are very similar work |
| 333511 | Industrial Molds | ✅ Shortlist (borderline) | Similar work, but customers are mostly not DoD |
| 332813 | Electroplating, Anodizing | ✅ Shortlist (borderline) | Matches our anodizing capability |
| 336412 | Aircraft Engines and Engine Parts | ✅ Shortlist | Where a lot of DoD machining money goes |
| 336413 | Other Aircraft Parts | ✅ Shortlist | Airframe parts made by precision suppliers |
| 332811, 332812 | Heat Treating; Coating/Engraving | ❌ | Services done "for the trade" (see below) |
| 332119, 332313 | Metal Stamping; Plate Work/Welding | ❌ | Different processes, not in our capability list |
| 332999 | Misc. Fabricated Metal | ❌ | Too broad a catch-all |
| 336370, 811310 | Auto Stamping; Machinery Repair | ❌ | Automotive; repair is a service, not manufacturing |
| 336415, 336419 | Missile/Space Vehicle Parts | ❌ | Prime-dominated and edges toward weapons |

**A finding that shaped the schema:** the official definitions say finishing shops (heat treating, plating, anodizing) work "for the trade", meaning on *other companies'* parts. A machine shop that anodizes its own parts is still classified as 332710. So **anodizing, heat treating, and powder coating are shop *capabilities*, not industries.** They belong in our `capability` table, not `naics_code`.

### Step 2: check real DoD spending (usaspending.gov)

We searched DoD contracts, FY2022–26, for each shortlisted code. A code needed **at least about 10 distinct vendors and about 30 awards**. With fewer vendors, "the top 3 take over 50%" is almost guaranteed and means nothing.

| Code | Massachusetts only | New England | Decision |
|---|---|---|---|
| 336412 Aircraft Engines | $9.92B | $37.85B | ✅ Keep |
| 336413 Other Aircraft Parts | $701M | $13.51B | ✅ Keep |
| 332722 Fasteners | $362M | $751M | ✅ Keep |
| 332710 Machine Shops | $5.2M, ~30 vendors | $25.1M, 63 vendors | ✅ Keep |
| 332721 Precision Turned | $491K, **only 8 vendors** | $2.5M, 24 vendors | ✅ Keep (New England only) |
| 333511 Industrial Molds | $403K | $417K | ❌ Drop: barely grows |
| 332813 Anodizing | $103K | $241K | ❌ Drop: too little |
| 333514 Dies, Tools, Jigs | **$0** | $43K | ❌ Drop: too little |

Figures are DoD contract obligations to recipients in each area, FY2022–26, retrieved 2026-11-18.

---

## 3. Why the scope changed to New England

**The problem:** in Massachusetts alone, small-shop codes barely registered. Machine Shops got about $5M over five years, and Precision Turned Products had only 8 vendors, too few to analyze.

**Why so small?** Small machine shops mostly work as **subcontractors** to big primes like GE and RTX, not directly for DoD. Also, the NAICS code on a contract belongs to the *contract*, not the company: a machine shop making engine parts for DoD shows up under 336412, not 332710.

**What New England fixes:**
- Machine Shops: 30 → **63** vendors; Precision Turned: 8 → **24** vendors.
- "New England's defense manufacturing base" is a clear, recognizable story.
- **Our proposal already allowed this** ("Massachusetts, with potential expansion to greater New England"), so it's not a scope change we have to justify.

**What stays the same:** the **matching** side (mock shops, certifications, bids, query 1) stays in **Massachusetts**.

---

## 4. What data we pulled today

All files are in `data/raw/`, which is **not** in GitHub (too large; see "How to get the data" below).

### USAspending.gov (real): DoD contracts

**Settings used** (anyone can reproduce this download in Advanced Search):

| Filter | Value |
|---|---|
| Fiscal years | FY2022, 2023, 2024, 2025, 2026 |
| Award type | Contracts only: definitive contracts, purchase orders, delivery orders, BPA calls |
| Awarding agency | Department of Defense (all branches) |
| Recipient location | CT, MA, ME, NH, RI, VT |
| NAICS | 332710, 332721, 332722, 336412, 336413 |
| Download options | Awards + Transactions + Sub-awards |

**Files received** (folder `data/raw/usaspending_ne_dod_fy22-26/`):

| File | Rows | Size | What it is | What we'll use it for |
|---|---|---|---|---|
| `Contracts_PrimeAwardSummaries_…csv` | 258,899 | 507 MB | One row per contract | Contract details for `contract_award` |
| `Contracts_PrimeTransactions_…csv` | 292,749 | 605 MB | One row per contract action | **All spending numbers** (five-year totals) |
| `Contracts_Subawards_…csv` | 5,995 | 7.8 MB | Subcontracts received by New England companies | Small suppliers that work under big primes |

Each file has about 100–300 columns; we'll keep only the ones we need.

### Census Bureau (real): NAICS codes

| File | What it is |
|---|---|
| `naics_2022_codes_2_6_digit.xlsx` | Every NAICS code (2- to 6-digit) with its official title. Lets us roll codes up (332710 → 3327 → 332). |
| `naics_2022_descriptions.xlsx` | The full official definition text for each code. |

### Small file that *is* in GitHub

`data/processed/scope_check_naics_summary.csv`: the per-NAICS summary table below, produced by `etl/explore_usaspending.py`.

---

## 5. Early findings (to confirm with our SQL queries)

These come from `etl/explore_usaspending.py` on the downloaded data. They are real numbers, but we should only present them once our own queries reproduce them.

| NAICS | Five-year obligations | Vendors | Top 3 vendors' share | Biggest vendor |
|---|---|---|---|---|
| 336412 Aircraft Engines | $35.6B | 93 | **99.3%** | RTX (77%) |
| 336413 Other Aircraft Parts | $12.4B | 197 | 86.0% | RTX (44%) |
| 332722 Fasteners | $751M | 173 | 96.2% | RTX (49%) |
| 332710 Machine Shops | $25.1M | 63 | 53.3% | Coronet Machinery (24%) |
| 332721 Precision Turned | $2.5M | 24 | 68.6% | B S T Systems (35%) |

**Possible headlines:**
1. **Aircraft engines are almost a monopoly:** three companies get 99.3% of the money. (Query 4.)
2. **Small businesses do most of the work orders but get almost none of the money:** 82% of transactions, 1.4% of dollars. Caveat: many of those are small DLA fastener orders, so we should break this down by code. (Query 2.)
3. **Machine shops are the healthiest supplier base:** 63 vendors, top 3 at 53%. A good contrast with engines.
4. **Small shops show up as subcontractors:** 497 New England companies received subcontracts, mostly under aircraft engine and parts primes.

---

## 6. Messy-data issues we found (good material for the presentation)

| Issue | Example | What we decided |
|---|---|---|
| **Award totals cover the whole contract life** | An FY2018 engine contract shows its full total, not just 2022–26 money. Using award totals would overstate engine spending by 78%. | Use **transactions** for all spending. |
| **NAICS and PSC disagree** | A $95M software contract coded as "aircraft parts". 48% of 336413's money is coded as services. | Keep everything, store PSC, show results with and without services. |
| **Negative amounts** | Some vendors have −$5,270 or −$7,001. | Keep them in totals; only count vendors with a positive total as active. |
| **Same company, several IDs** | Raytheon appears twice. | Count companies by UEI, not name. |
| **Vendors that don't look like manufacturers** | A logistics company and an environmental services company under manufacturing codes; RTX as the top "fastener" vendor. | Check against SAM.gov company data (issue #10) before calling anyone a manufacturer. |
| **Download dialog counts were wrong** | Dialog promised 59,033 subawards; file has 5,995. | The subaward file filters by the *subcontractor's* location. Use the files as delivered. |

---

## 7. How to get the data on your computer

The raw files are too big for GitHub (single files over 100 MB are rejected, and our rules say never commit raw data). Two options:

1. **Get the shared copy** (fastest). The files are attached to the GitHub Release [`data-2026-11-18`](https://github.com/SijingDeng24/defense-supplier-db/releases/tag/data-2026-11-18). The repo is private, so you must be signed in to GitHub and have accepted your collaborator invite.
   - [`usaspending_ne_dod_fy22-26.zip`](https://github.com/SijingDeng24/defense-supplier-db/releases/download/data-2026-11-18/usaspending_ne_dod_fy22-26.zip) (39 MB; about 1.1 GB unzipped)
   - `naics_2022_codes_2_6_digit.xlsx` and `naics_2022_descriptions.xlsx` (on the same release page)

   Click the links in your browser to download, then move the files into the repo and unzip, from the repo folder:
   ```bash
   mv ~/Downloads/usaspending_ne_dod_fy22-26.zip ~/Downloads/naics_2022_*.xlsx data/raw/
   unzip data/raw/usaspending_ne_dod_fy22-26.zip -d data/raw/usaspending_ne_dod_fy22-26
   ```

2. **Re-download it yourself:** go to usaspending.gov → Search → Advanced Search, set the filters in section 4, click Download, and choose Awards + Transactions + Sub-awards. It took about an hour to prepare.

Then check it worked:
```bash
python etl/explore_usaspending.py
```
You should see the same table as section 5.

---

## 8. What's next

| Issue | Task | Status |
|---|---|---|
| #5 | Everyone picks a role | Needs replies in Teams |
| #7 | Write the schema (`sql/schema.sql`) | Next. Today's findings add: a transactions table, PSC on contracts, a subawards table, contract NAICS vs. company NAICS |
| #8 | Local setup: follow the README "Setup" section | Sijing done; everyone else please do it and run `python etl/check_db.py --create` |
| #9 | Clean the USAspending data | Download done; cleaning script next |
| #10 | SAM.gov opportunities and company data | Open: also needed to verify the odd vendors |
| #11 | Load the NAICS table | Files downloaded; cleaning script next |
| #12 | EER diagram | Waits for the schema |
