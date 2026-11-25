"""Generate the mock (synthetic) data for the shop-matching side of the database.

Run from the repo root:
    python3 etl/generate_mock.py

What it writes (all to data/processed/, all rows have data_source = 'MOCK'):
    mock_certification.csv                   reference list of certifications
    mock_capability.csv                      reference list of manufacturing processes
    mock_material.csv                        reference list of materials
    mock_company.csv                         fictional Massachusetts shops (same columns as company.csv)
    mock_company_naics.csv                   NAICS codes for the fictional shops
    mock_company_certification.csv           certifications each shop holds (some expired)
    mock_company_capability.csv              processes each shop runs, with max part size and tolerance
    mock_company_material.csv                materials each shop works with
    mock_opportunity_itar.csv                ITAR flag for the real opportunities that have mock data
    mock_opportunity_cert_requirement.csv    certifications a real opportunity requires (mock)
    mock_opportunity_capability_requirement.csv  processes a real opportunity requires (mock)
    mock_bid.csv                             bids by fictional shops (won/lost on closed, pending on open)

It reads opportunity.csv and company.csv but never edits a real CSV.

Reproducibility: random.seed(42) and a fixed "as of" date (2026-11-21, the day the
SAM.gov opportunity snapshot was taken), so every run gives byte-identical files.
We never iterate over a Python set, because set order changes between runs.
"""
from __future__ import annotations

import csv
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
SEED = 42
AS_OF = date(2026, 11, 21)              # opportunity snapshot date; "today" for the mock data
TRIGGER_SAFE_UNTIL = AS_OF + timedelta(days=30)  # ITAR bidders stay registered past the Dec 3 demo
PAST_BID_START = date(2024, 11, 21)     # past bids only on opportunities closed in the last 2 years
N_SHOPS = 80
MOCK = "MOCK"
SCOPE_NAICS = ["332710", "332721", "332722", "336412", "336413"]

REPO_ROOT = Path(__file__).resolve().parents[1]
PROCESSED = REPO_ROOT / "data" / "processed"

# ---------------------------------------------------------------------------
# Reference lists (real standards and processes; the list itself is our choice)
# ---------------------------------------------------------------------------
# (code, name, issuing body, validity in years, earliest plausible issue date)
CERTIFICATIONS = [
    ("ISO9001", "ISO 9001:2015", "ISO (via accredited registrar)", 3, None),
    ("AS9100", "AS9100D", "IAQG (via accredited registrar)", 3, None),
    ("ITAR", "ITAR Registration", "U.S. Department of State, DDTC", 1, None),
    ("CMMC_L1", "CMMC Level 1", "DoD (annual self-assessment)", 1, date(2025, 1, 1)),
    ("CMMC_L2", "CMMC Level 2", "DoD (C3PAO assessment)", 3, date(2025, 1, 1)),
    ("CMMC_L3", "CMMC Level 3", "DoD (DIBCAC assessment)", 3, date(2025, 1, 1)),
    ("NADCAP_HT", "Nadcap Heat Treating", "Performance Review Institute", 2, None),
    ("NADCAP_CP", "Nadcap Chemical Processing", "Performance Review Institute", 2, None),
    ("NADCAP_NDT", "Nadcap Nondestructive Testing", "Performance Review Institute", 2, None),
    ("ISO14001", "ISO 14001:2015", "ISO (via accredited registrar)", 3, None),
    ("JCP", "JCP Certification (DD Form 2345)", "DLA Joint Certification Program", 5, None),
]
CMMC_CODES = ["CMMC_L1", "CMMC_L2", "CMMC_L3"]

# (code, name, category, (min, max) part size in inches, tolerances a shop might hold, or None)
CAPABILITIES = [
    ("MILL3", "3-axis CNC milling", "Machining", (12, 60), [0.005, 0.002, 0.001, 0.0005]),
    ("MILL5", "5-axis CNC milling", "Machining", (10, 40), [0.001, 0.0005, 0.0002]),
    ("TURN", "CNC turning", "Machining", (6, 30), [0.002, 0.001, 0.0005]),
    ("SWISS", "Swiss-type turning", "Machining", (2, 12), [0.0005, 0.0002, 0.0001]),
    ("WEDM", "Wire EDM", "Machining", (8, 24), [0.0002, 0.0001]),
    ("SEDM", "Sinker EDM", "Machining", (6, 18), [0.0005, 0.0002]),
    ("GRIND", "Surface grinding", "Machining", (12, 36), [0.0002, 0.0001]),
    ("WATERJET", "Abrasive waterjet cutting", "Cutting", (48, 144), [0.010, 0.005, 0.003]),
    ("WELD", "TIG welding", "Fabrication", (24, 96), [0.030, 0.015]),
    ("ANODIZE2", "Anodizing (Type II)", "Finishing", (24, 96), None),
    ("ANODIZE3", "Hard anodizing (Type III)", "Finishing", (24, 72), None),
    ("PASSIVATE", "Passivation", "Finishing", (24, 72), None),
    ("POWDER", "Powder coating", "Finishing", (36, 120), None),
    ("HEATTREAT", "Heat treating", "Finishing", (24, 72), None),
    ("CMM", "CMM inspection", "Inspection", (18, 48), [0.0002, 0.0001, 0.00005]),
]

# (name, family)
MATERIALS = [
    ("6061-T6 aluminum", "Aluminum"),
    ("7075-T6 aluminum", "Aluminum"),
    ("1018 steel", "Carbon steel"),
    ("4140 steel", "Alloy steel"),
    ("304 stainless steel", "Stainless steel"),
    ("17-4 PH stainless steel", "Stainless steel"),
    ("Delrin (acetal)", "Plastic"),
    ("PEEK", "Plastic"),
    ("Ti-6Al-4V titanium", "Titanium"),
    ("Inconel 718", "Nickel alloy"),
    ("C360 brass", "Copper alloy"),
]

# Fictional name parts. Combined names are checked against real company names below.
NAME_PREFIXES = [
    "Alderbrook", "Ashgrove", "Beacon Hollow", "Birchmont", "Brindle", "Cobble Hill",
    "Copperline", "Cranberry Bog", "Driftstone", "Elmhaven", "Fernwick", "Foxhollow",
    "Glenmere", "Harborlight", "Heronfield", "Ironbark", "Juniper Ridge", "Kettle Pond",
    "Larchwood", "Millbrook", "Moraine", "Northgate", "Oakhurst", "Quarrystone",
    "Riverbend", "Saltmarsh", "Silverbirch", "Tamarack", "Thornbury", "Upland",
    "Westerly", "Whitcomb", "Willowmere", "Wrenfield", "Yarrow", "Bramblewood",
]
NAME_SUFFIXES = [
    "Precision Machining LLC", "Machine Works Inc", "Manufacturing Co", "Tool & Die Inc",
    "Precision LLC", "Machine Co", "Components Inc", "Engineering Corp", "CNC LLC",
]

# How each kind of shop is built. Numbers are probabilities.
SHOP_PROFILES = {
    "job_shop": {
        "weight": 0.4,
        "n_certs": ([1, 2, 3], [5, 4, 1]),
        "certs": {"ISO9001": 0.8, "ITAR": 0.2, "CMMC_L1": 0.4, "JCP": 0.3, "ISO14001": 0.05},
        "caps": {"MILL3": 0.9, "TURN": 0.7, "WATERJET": 0.3, "WELD": 0.3, "GRIND": 0.2,
                 "CMM": 0.3, "ANODIZE2": 0.1},
        "materials": {"6061-T6 aluminum": 0.9, "1018 steel": 0.8, "304 stainless steel": 0.6,
                      "Delrin (acetal)": 0.6, "4140 steel": 0.4, "C360 brass": 0.3,
                      "7075-T6 aluminum": 0.2},
    },
    "aerospace": {
        "weight": 0.4,
        "n_certs": ([2, 3, 4, 5], [3, 4, 3, 2]),
        "certs": {"AS9100": 0.9, "ISO9001": 0.3, "ITAR": 0.7, "CMMC_L1": 0.3, "CMMC_L2": 0.5,
                  "CMMC_L3": 0.03, "JCP": 0.4, "NADCAP_CP": 0.1, "NADCAP_HT": 0.1,
                  "ISO14001": 0.1},
        "caps": {"MILL3": 0.9, "MILL5": 0.8, "TURN": 0.7, "SWISS": 0.2, "WEDM": 0.3,
                 "GRIND": 0.3, "CMM": 0.9, "ANODIZE2": 0.3, "ANODIZE3": 0.2, "PASSIVATE": 0.3},
        "materials": {"6061-T6 aluminum": 0.9, "7075-T6 aluminum": 0.7, "304 stainless steel": 0.7,
                      "17-4 PH stainless steel": 0.6, "Ti-6Al-4V titanium": 0.5,
                      "Inconel 718": 0.3, "PEEK": 0.3, "Delrin (acetal)": 0.5, "4140 steel": 0.4},
    },
    "specialist": {
        "weight": 0.2,
        "n_certs": ([1, 2, 3, 4], [3, 4, 2, 1]),
        "certs": {"ISO9001": 0.5, "AS9100": 0.5, "NADCAP_HT": 0.4, "NADCAP_CP": 0.4,
                  "NADCAP_NDT": 0.3, "ITAR": 0.3, "CMMC_L1": 0.3},
        "caps": {"CMM": 0.5, "MILL3": 0.4},
        "materials": {"6061-T6 aluminum": 0.6, "304 stainless steel": 0.6, "1018 steel": 0.4,
                      "17-4 PH stainless steel": 0.4, "Ti-6Al-4V titanium": 0.3,
                      "Inconel 718": 0.3, "Delrin (acetal)": 0.3, "C360 brass": 0.3,
                      "4140 steel": 0.3},
    },
}
# A specialist shop is built around one specialty, which forces these capabilities.
SPECIALTIES = {
    "edm": ["WEDM", "SEDM"],
    "swiss": ["SWISS", "TURN"],
    "finishing": ["ANODIZE2", "ANODIZE3", "PASSIVATE", "HEATTREAT", "POWDER"],
    "grinding": ["GRIND", "MILL3"],
}

# What a mock opportunity requires, by NAICS code.
#   n: how many open, biddable opportunities get mock requirements
#   itar: chance the opportunity is ITAR-controlled
#   as9100 / iso9001: chance of each quality requirement (at most one)
#   nadcap: chances of Nadcap requirements
#   caps: chance each capability is required
REQUIREMENT_PROFILES = {
    "332710": {"n": 20, "itar": 0.10, "as9100": 0.15, "iso9001": 0.50, "nadcap": {},
               "caps": {"MILL3": 0.6, "MILL5": 0.2, "TURN": 0.4, "WATERJET": 0.1, "WEDM": 0.1,
                        "GRIND": 0.1, "CMM": 0.3}},
    "332721": {"n": 6, "itar": 0.10, "as9100": 0.20, "iso9001": 0.50, "nadcap": {},
               "caps": {"SWISS": 0.6, "TURN": 0.5, "CMM": 0.3}},
    "332722": {"n": 30, "itar": 0.10, "as9100": 0.20, "iso9001": 0.50,
               "nadcap": {"NADCAP_HT": 0.10},
               "caps": {"TURN": 0.8, "HEATTREAT": 0.2, "PASSIVATE": 0.2, "CMM": 0.2}},
    "336412": {"n": 24, "itar": 0.30, "as9100": 0.80, "iso9001": 0.10,
               "nadcap": {"NADCAP_HT": 0.15},
               "caps": {"MILL5": 0.6, "TURN": 0.4, "GRIND": 0.3, "HEATTREAT": 0.2, "CMM": 0.6}},
    "336413": {"n": 40, "itar": 0.30, "as9100": 0.80, "iso9001": 0.10,
               "nadcap": {"NADCAP_CP": 0.10},
               "caps": {"MILL3": 0.5, "MILL5": 0.4, "TURN": 0.3, "ANODIZE2": 0.3,
                        "ANODIZE3": 0.1, "CMM": 0.5}},
}
# How many closed opportunities per NAICS get past (won/lost) bids.
PAST_BID_TARGETS = {"332710": 15, "332721": 8, "332722": 30, "336412": 25, "336413": 40}
# Rough contract value range per NAICS, used only to make bid amounts look plausible.
BID_VALUE_RANGES = {
    "332710": (5_000, 150_000), "332721": (2_000, 60_000), "332722": (1_000, 80_000),
    "336412": (20_000, 900_000), "336413": (10_000, 500_000),
}

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def read_csv(name: str) -> list[dict[str, str]]:
    with open(PROCESSED / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(name: str, fieldnames: list[str], rows: list[dict]) -> None:
    with open(PROCESSED / name, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def parse_date(text: str) -> date | None:
    """Parse 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS'; return None if blank."""
    if not text:
        return None
    return datetime.strptime(text[:10], "%Y-%m-%d").date()


def random_date(start: date, end: date) -> date:
    """A random date between start and end, inclusive."""
    return start + timedelta(days=random.randint(0, (end - start).days))


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # Feb 29 in a non-leap year
        return d.replace(year=d.year + years, day=28)


def pick_by_probability(probabilities: dict[str, float]) -> list[str]:
    """Keep each key independently with its probability (dict order is fixed)."""
    return [key for key, p in probabilities.items() if random.random() < p]


def weighted_sample(weights: dict[str, float], k: int) -> list[str]:
    """Pick k distinct keys, more likely to pick keys with bigger weights."""
    pool = dict(weights)
    chosen: list[str] = []
    while pool and len(chosen) < k:
        key = random.choices(list(pool), weights=list(pool.values()))[0]
        chosen.append(key)
        del pool[key]
    return chosen


def money(x: float) -> str:
    return f"{x:.2f}"


def tol(x: float | None) -> str:
    return "" if x is None else f"{x:.5f}"

# ---------------------------------------------------------------------------
# Reference tables
# ---------------------------------------------------------------------------

def build_reference_tables() -> tuple[list[dict], list[dict], list[dict]]:
    certs = [
        {"cert_id": i, "cert_code": code, "cert_name": name, "issuing_body": body,
         "validity_years": years, "data_source": MOCK}
        for i, (code, name, body, years, _) in enumerate(CERTIFICATIONS, start=1)
    ]
    caps = [
        {"capability_id": i, "capability_code": code, "capability_name": name,
         "category": category, "data_source": MOCK}
        for i, (code, name, category, _, _) in enumerate(CAPABILITIES, start=1)
    ]
    materials = [
        {"material_id": i, "material_name": name, "material_family": family, "data_source": MOCK}
        for i, (name, family) in enumerate(MATERIALS, start=1)
    ]
    return certs, caps, materials

# ---------------------------------------------------------------------------
# Shops
# ---------------------------------------------------------------------------

def massachusetts_locations() -> list[tuple[str, str]]:
    """Real (city, zip5) pairs from the MA companies in company.csv, sorted and deduplicated."""
    pairs = {(r["city"], r["zip5"]) for r in read_csv("company.csv")
             if r["state_code"] == "MA" and r["city"] and r["zip5"]}
    return sorted(pairs)


def real_company_names() -> list[str]:
    names = [r["company_name"].upper() for r in read_csv("company.csv")]
    names += [r["sam_legal_name"].upper() for r in read_csv("company_sam.csv")]
    return sorted(names)


def build_shops(locations: list[tuple[str, str]]) -> list[dict]:
    real_names = real_company_names()
    all_names = [f"{p} {s}" for p in NAME_PREFIXES for s in NAME_SUFFIXES]
    random.shuffle(all_names)
    names = [n for n in all_names if n.upper() not in real_names][:N_SHOPS]

    profiles = list(SHOP_PROFILES)
    profile_weights = [SHOP_PROFILES[p]["weight"] for p in profiles]
    shops = []
    for i, name in enumerate(names, start=1):
        city, zip5 = random.choice(locations)
        profile = random.choices(profiles, weights=profile_weights)[0]
        shops.append({
            "uei": f"MOCK{i:08d}",          # 12 characters, like a real UEI, but clearly fake
            "company_name": name,
            "city": city,
            "zip5": zip5,
            "profile": profile,             # internal only, not written to the CSV
            "specialty": random.choice(list(SPECIALTIES)) if profile == "specialist" else "",
        })
    return shops


def company_rows(shops: list[dict]) -> list[dict]:
    return [{
        "uei": s["uei"], "company_name": s["company_name"], "parent_uei": "", "parent_name": "",
        "cage_code": "",  # left blank so a mock shop can never share a real CAGE code
        "city": s["city"], "state_code": "MA", "zip5": s["zip5"], "country_code": "USA",
        "is_ne_prime_recipient": 0, "is_ne_subawardee": 0, "data_source": MOCK,
    } for s in shops]


def certificate_dates(validity: int, earliest: date | None, expired: bool) -> tuple[date, date]:
    """Issue and expiry dates for one certificate, active or expired as of AS_OF."""
    span = (add_years(AS_OF, 0) - add_years(AS_OF, -validity)).days
    if expired:
        issued = AS_OF - timedelta(days=random.randint(span + 1, span + 540))
    else:
        issued = AS_OF - timedelta(days=random.randint(1, span - 1))
    if earliest and issued < earliest:      # e.g. CMMC certificates did not exist before 2025
        issued = random_date(earliest, AS_OF - timedelta(days=1))
    return issued, add_years(issued, validity)


def build_company_certifications(shops: list[dict], cert_ids: dict[str, int]) -> list[dict]:
    info = {code: (years, earliest) for code, _, _, years, earliest in CERTIFICATIONS}
    rows = []
    for shop in shops:
        profile = SHOP_PROFILES[shop["profile"]]
        n = random.choices(*profile["n_certs"])[0]
        weights = dict(profile["certs"])
        chosen: list[str] = []
        while weights and len(chosen) < n:
            code = weighted_sample(weights, 1)[0]
            chosen.append(code)
            del weights[code]
            if code in CMMC_CODES:          # a shop holds at most one CMMC level
                for other in CMMC_CODES:
                    weights.pop(other, None)
        for code in sorted(chosen, key=lambda c: cert_ids[c]):
            years, earliest = info[code]
            issued, expires = certificate_dates(years, earliest, expired=random.random() < 0.15)
            rows.append({"uei": shop["uei"], "cert_id": cert_ids[code],
                         "issued_date": issued.isoformat(), "expires_date": expires.isoformat(),
                         "data_source": MOCK})
    return rows


def build_company_capabilities(shops: list[dict], cap_ids: dict[str, int]) -> list[dict]:
    specs = {code: (size, tols) for code, _, _, size, tols in CAPABILITIES}
    rows = []
    for shop in shops:
        chosen = pick_by_probability(SHOP_PROFILES[shop["profile"]]["caps"])
        if shop["specialty"]:
            chosen += SPECIALTIES[shop["specialty"]]
        if len(chosen) < 2:                 # every shop machines something
            chosen += ["MILL3", "TURN"]
        unique = sorted(dict.fromkeys(chosen), key=lambda c: cap_ids[c])
        for code in unique:
            (low, high), tols = specs[code]
            rows.append({
                "uei": shop["uei"], "capability_id": cap_ids[code],
                "max_part_size_in": f"{random.uniform(low, high):.1f}",
                "tolerance_in": tol(random.choice(tols) if tols else None),
                "data_source": MOCK,
            })
    return rows


def build_company_materials(shops: list[dict], material_ids: dict[str, int]) -> list[dict]:
    rows = []
    for shop in shops:
        chosen = pick_by_probability(SHOP_PROFILES[shop["profile"]]["materials"])
        if len(chosen) < 2:
            chosen = ["6061-T6 aluminum", "304 stainless steel"]
        for name in sorted(chosen, key=lambda m: material_ids[m]):
            rows.append({"uei": shop["uei"], "material_id": material_ids[name], "data_source": MOCK})
    return rows


def build_company_naics(shops: list[dict], cap_rows: list[dict], cap_ids: dict[str, int]) -> list[dict]:
    caps_by_shop: dict[str, list[int]] = {}
    for r in cap_rows:
        caps_by_shop.setdefault(r["uei"], []).append(r["capability_id"])
    rows = []
    for shop in shops:
        turns = cap_ids["TURN"] in caps_by_shop[shop["uei"]]
        if shop["specialty"] == "swiss":
            codes = ["332721", "332710"] + (["332722"] if random.random() < 0.4 else [])
        elif shop["profile"] == "aerospace":
            codes = ["332710"] + pick_by_probability({"336413": 0.7, "336412": 0.3, "332722": 0.1})
        else:
            extra = pick_by_probability({"332722": 0.2, "332721": 0.2}) if turns else []
            codes = ["332710"] + extra
        for i, code in enumerate(codes):
            rows.append({"uei": shop["uei"], "naics_code": code, "is_primary": int(i == 0),
                         "sba_small_business": "Y", "data_source": MOCK})
    return rows

# ---------------------------------------------------------------------------
# Opportunity requirements and ITAR flags
# ---------------------------------------------------------------------------

def choose_requirements(naics: str) -> tuple[list[str], list[tuple[str, float | None]], int]:
    """Random cert codes, (capability code, required tolerance) pairs, and ITAR flag."""
    p = REQUIREMENT_PROFILES[naics]
    certs: list[str] = []
    r = random.random()
    if r < p["as9100"]:
        certs.append("AS9100")
    elif r < p["as9100"] + p["iso9001"]:
        certs.append("ISO9001")
    r = random.random()
    if r < 0.30:
        certs.append("CMMC_L1")
    elif r < 0.50:
        certs.append("CMMC_L2")
    if random.random() < 0.15:
        certs.append("JCP")
    certs += pick_by_probability(p["nadcap"])
    itar = int(random.random() < p["itar"])
    if itar:
        certs.append("ITAR")                # ITAR jobs require an ITAR registration

    cap_codes = pick_by_probability(p["caps"]) or [max(p["caps"], key=p["caps"].get)]
    tolerances = {code: tols for code, _, _, _, tols in CAPABILITIES}
    caps = []
    for code in cap_codes:
        tols = tolerances[code]
        required = None
        if tols and random.random() < 0.4:  # sometimes the job calls out a tight tolerance
            required = random.choice(tols + [0.005])
        caps.append((code, required))
    return certs, caps, itar


def build_requirements(open_opps: list[dict]) -> tuple[dict, dict, dict, str]:
    """Return {notice_id: [cert codes]}, {notice_id: [(cap code, tol)]}, {notice_id: itar}, and the
    notice_id of the opportunity built on purpose to have zero qualified shops."""
    by_naics = {code: [o for o in open_opps if o["naics_code"] == code] for code in SCOPE_NAICS}
    cert_reqs: dict[str, list[str]] = {}
    cap_reqs: dict[str, list[tuple[str, float | None]]] = {}
    itar: dict[str, int] = {}
    for code in SCOPE_NAICS:
        pool = by_naics[code]
        for opp in random.sample(pool, min(REQUIREMENT_PROFILES[code]["n"], len(pool))):
            nid = opp["notice_id"]
            cert_reqs[nid], cap_reqs[nid], itar[nid] = choose_requirements(code)

    # Edge case for query 5: one engine-parts job that needs a wire EDM tolerance (0.00005 in)
    # tighter than any mock shop can hold (best is 0.0001 in), so nobody can bid on it.
    zero_match = sorted(n for n in cert_reqs if by_naics_lookup(open_opps, n) == "336412")[0]
    cert_reqs[zero_match] = ["AS9100", "CMMC_L2", "ITAR"]
    cap_reqs[zero_match] = [("WEDM", 0.00005), ("CMM", None)]
    itar[zero_match] = 1
    return cert_reqs, cap_reqs, itar, zero_match


def by_naics_lookup(opps: list[dict], notice_id: str) -> str:
    return next(o["naics_code"] for o in opps if o["notice_id"] == notice_id)

# ---------------------------------------------------------------------------
# Matching (the same logic query 1 / match_shops will use in SQL)
# ---------------------------------------------------------------------------

class ShopIndex:
    """Fast lookups of what each shop holds."""

    def __init__(self, cert_rows: list[dict], cap_rows: list[dict]):
        self.certs: dict[str, dict[int, tuple[date, date]]] = {}
        for r in cert_rows:
            self.certs.setdefault(r["uei"], {})[r["cert_id"]] = (
                parse_date(r["issued_date"]), parse_date(r["expires_date"]))
        self.caps: dict[str, dict[int, float | None]] = {}
        for r in cap_rows:
            self.caps.setdefault(r["uei"], {})[r["capability_id"]] = (
                float(r["tolerance_in"]) if r["tolerance_in"] else None)

    def has_active_cert(self, uei: str, cert_id: int, on: date) -> bool:
        dates = self.certs.get(uei, {}).get(cert_id)
        return dates is not None and dates[0] <= on <= dates[1]

    def has_capability(self, uei: str, cap_id: int, required_tol: float | None) -> bool:
        caps = self.caps.get(uei, {})
        if cap_id not in caps:
            return False
        if required_tol is None:
            return True
        shop_tol = caps[cap_id]
        return shop_tol is not None and shop_tol <= required_tol

    def requirements_met(self, uei: str, cert_ids: list[int],
                         caps: list[tuple[int, float | None]]) -> int:
        met = sum(self.has_active_cert(uei, c, AS_OF) for c in cert_ids)
        met += sum(self.has_capability(uei, c, t) for c, t in caps)
        return met


def itar_ok(index: ShopIndex, uei: str, itar_cert_id: int, bid_date: date) -> bool:
    """The trigger's rule: ITAR bids need an ITAR registration that is active on the bid date.
    We also require it to stay active past TRIGGER_SAFE_UNTIL so a load in December passes."""
    dates = index.certs.get(uei, {}).get(itar_cert_id)
    return dates is not None and dates[0] <= bid_date and dates[1] >= TRIGGER_SAFE_UNTIL

# ---------------------------------------------------------------------------
# Bids
# ---------------------------------------------------------------------------

def bid_window(opp: dict) -> tuple[date, date] | None:
    """Dates a shop could have bid: from posting to the day before the deadline (or AS_OF)."""
    posted = parse_date(opp["posted_date"])
    deadline = parse_date(opp["response_deadline_utc"])
    end = min(deadline - timedelta(days=1), AS_OF) if deadline else AS_OF
    start = posted or (end - timedelta(days=14))
    return (start, end) if start <= end else None


def build_pending_bids(open_ids: list[str], opps: dict[str, dict], match_counts: dict,
                       n_reqs: dict[str, int], itar: dict[str, int],
                       index: ShopIndex, itar_cert_id: int) -> list[dict]:
    rows = []
    for nid in open_ids:
        window = bid_window(opps[nid])
        if window is None:
            continue
        # Qualified shops are 3x as likely to bid as shops meeting at least half the requirements.
        weights = {}
        for uei, met in match_counts[nid].items():
            if met == n_reqs[nid]:
                weights[uei] = 3.0
            elif met * 2 >= n_reqs[nid]:
                weights[uei] = 1.0
        k = random.choices([0, 1, 2, 3, 4], weights=[2, 3, 3, 2, 1])[0]
        low, high = BID_VALUE_RANGES[opps[nid]["naics_code"]]
        base = random.uniform(low, high)
        for uei in weighted_sample(weights, k):
            bid_date = random_date(*window)
            if itar[nid] and not itar_ok(index, uei, itar_cert_id, bid_date):
                continue
            rows.append({"notice_id": nid, "uei": uei, "bid_date": bid_date.isoformat(),
                         "bid_amount": money(base * random.uniform(0.85, 1.30)),
                         "bid_status": "pending"})
    return rows


def build_past_bids(closed_opps: list[dict], shops: list[dict], naics_rows: list[dict],
                    index: ShopIndex, itar_cert_id: int) -> tuple[list[dict], dict[str, int]]:
    """Won/lost bids on real closed opportunities (past performance for query 6)."""
    shops_by_naics: dict[str, list[str]] = {}
    for r in naics_rows:
        shops_by_naics.setdefault(r["naics_code"], []).append(r["uei"])
    all_ueis = [s["uei"] for s in shops]

    rows: list[dict] = []
    itar: dict[str, int] = {}
    for code in SCOPE_NAICS:
        pool = [o for o in closed_opps if o["naics_code"] == code]
        chosen = random.sample(pool, min(PAST_BID_TARGETS[code], len(pool)))
        for opp in sorted(chosen, key=lambda o: o["notice_id"]):
            window = bid_window(opp)
            if window is None:
                continue
            is_itar = int(random.random() < REQUIREMENT_PROFILES[code]["itar"])
            candidates = shops_by_naics.get(code, [])
            if len(candidates) < 3:
                candidates = all_ueis
            bidders = random.sample(candidates, min(random.randint(1, 5), len(candidates)))
            low, high = BID_VALUE_RANGES[code]
            base = random.uniform(low, high)
            opp_bids = []
            for uei in sorted(bidders):
                bid_date = random_date(*window)
                if is_itar and not itar_ok(index, uei, itar_cert_id, bid_date):
                    continue
                opp_bids.append({"notice_id": opp["notice_id"], "uei": uei,
                                 "bid_date": bid_date.isoformat(),
                                 "bid_amount": money(base * random.uniform(0.85, 1.30)),
                                 "bid_status": "lost"})
            if not opp_bids:
                continue
            # About 65% of the time one of our shops won; otherwise the award went elsewhere.
            if random.random() < 0.65:
                if random.random() < 0.75:  # usually the lowest price wins
                    winner = min(opp_bids, key=lambda b: float(b["bid_amount"]))
                else:
                    winner = random.choice(opp_bids)
                winner["bid_status"] = "won"
            itar[opp["notice_id"]] = is_itar
            rows += opp_bids
    return rows, itar

# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def run_checks(cert_rows: list[dict], match_counts: dict, n_reqs: dict, zero_match: str,
               bids: list[dict], itar: dict[str, int], index: ShopIndex,
               itar_cert_id: int, real_ueis: list[str]) -> list[str]:
    """Return a list of failures (empty means every edge case is present)."""
    failures = []
    expired = sum(parse_date(r["expires_date"]) < AS_OF for r in cert_rows)
    qualified = {nid: sum(m == n_reqs[nid] for m in counts.values())
                 for nid, counts in match_counts.items()}
    partial = sum(0 < m < n_reqs[nid] for nid, counts in match_counts.items()
                  for m in counts.values())
    zero = [nid for nid, q in qualified.items() if q == 0]
    statuses = [b["bid_status"] for b in bids]
    itar_violations = [b for b in bids if itar.get(b["notice_id"])
                       and not itar_ok(index, b["uei"], itar_cert_id, parse_date(b["bid_date"]))]
    real_collisions = [b for b in bids if b["uei"] in real_ueis]

    print("\nEdge-case checks (as of", AS_OF.isoformat() + "):")
    print(f"  expired certifications ............ {expired}")
    print(f"  partial matches (shop, opp pairs) . {partial}")
    print(f"  opportunities with 0 qualified .... {len(zero)} (built on purpose: {zero_match})")
    print(f"  opportunities with >=1 qualified .. {len(qualified) - len(zero)}")
    print(f"  bids won / lost / pending ......... "
          f"{statuses.count('won')} / {statuses.count('lost')} / {statuses.count('pending')}")
    print(f"  ITAR rule violations .............. {len(itar_violations)}")

    if expired == 0:
        failures.append("no expired certification")
    if partial == 0:
        failures.append("no partial match")
    if zero_match not in zero:
        failures.append(f"designed zero-match opportunity {zero_match} has a qualified shop")
    if len(zero) == len(qualified):
        failures.append("no opportunity has a qualified shop")
    if "won" not in statuses or "lost" not in statuses:
        failures.append("need both won and lost bids")
    if itar_violations:
        failures.append(f"{len(itar_violations)} bids break the ITAR rule")
    if real_collisions:
        failures.append("a bid uses a real UEI")
    return failures

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    random.seed(SEED)

    # Real inputs (read only)
    opportunities = read_csv("opportunity.csv")
    opps = {o["notice_id"]: o for o in opportunities}
    real_ueis = sorted(r["uei"] for r in read_csv("company.csv"))
    in_scope = [o for o in opportunities if o["naics_code"] in SCOPE_NAICS]
    open_opps = sorted((o for o in in_scope if o["is_open"] == "1" and o["is_biddable"] == "1"),
                       key=lambda o: o["notice_id"])
    closed_opps = sorted((o for o in in_scope if o["is_open"] == "0" and o["is_biddable"] == "1"
                          and parse_date(o["response_deadline_utc"])
                          and PAST_BID_START <= parse_date(o["response_deadline_utc"]) < AS_OF),
                         key=lambda o: o["notice_id"])

    # Reference tables
    cert_table, cap_table, material_table = build_reference_tables()
    cert_ids = {r["cert_code"]: r["cert_id"] for r in cert_table}
    cap_ids = {r["capability_code"]: r["capability_id"] for r in cap_table}
    material_ids = {r["material_name"]: r["material_id"] for r in material_table}

    # Shops and what they hold
    shops = build_shops(massachusetts_locations())
    mock_ueis = [s["uei"] for s in shops]
    assert not [u for u in mock_ueis if u in real_ueis], "mock UEI collides with a real UEI"
    company_cert = build_company_certifications(shops, cert_ids)
    company_cap = build_company_capabilities(shops, cap_ids)
    company_mat = build_company_materials(shops, material_ids)
    company_naics = build_company_naics(shops, company_cap, cap_ids)
    index = ShopIndex(company_cert, company_cap)

    # Requirements on a subset of real open opportunities
    cert_reqs, cap_reqs, itar, zero_match = build_requirements(open_opps)
    open_ids = sorted(cert_reqs)
    req_cert_ids = {n: [cert_ids[c] for c in cert_reqs[n]] for n in open_ids}
    req_caps = {n: [(cap_ids[c], t) for c, t in cap_reqs[n]] for n in open_ids}
    n_reqs = {n: len(req_cert_ids[n]) + len(req_caps[n]) for n in open_ids}
    match_counts = {n: {u: index.requirements_met(u, req_cert_ids[n], req_caps[n])
                        for u in mock_ueis} for n in open_ids}

    # Bids
    itar_cert_id = cert_ids["ITAR"]
    pending = build_pending_bids(open_ids, opps, match_counts, n_reqs, itar, index, itar_cert_id)
    past, past_itar = build_past_bids(closed_opps, shops, company_naics, index, itar_cert_id)
    itar.update(past_itar)
    bids = sorted(past + pending, key=lambda b: (b["notice_id"], b["uei"]))
    for i, b in enumerate(bids, start=1):
        b["bid_id"] = i
        b["data_source"] = MOCK

    failures = run_checks(company_cert, match_counts, n_reqs, zero_match, bids, itar,
                          index, itar_cert_id, real_ueis)
    if failures:
        sys.exit("FAILED: " + "; ".join(failures) + " (no files written)")

    # Write everything
    outputs = [
        ("mock_certification.csv", cert_table),
        ("mock_capability.csv", cap_table),
        ("mock_material.csv", material_table),
        ("mock_company.csv", company_rows(shops)),
        ("mock_company_naics.csv", company_naics),
        ("mock_company_certification.csv", company_cert),
        ("mock_company_capability.csv", company_cap),
        ("mock_company_material.csv", company_mat),
        ("mock_opportunity_itar.csv",
         [{"notice_id": n, "is_itar_controlled": itar[n], "data_source": MOCK}
          for n in sorted(itar)]),
        ("mock_opportunity_cert_requirement.csv",
         [{"notice_id": n, "cert_id": c, "data_source": MOCK}
          for n in open_ids for c in sorted(req_cert_ids[n])]),
        ("mock_opportunity_capability_requirement.csv",
         [{"notice_id": n, "capability_id": c, "required_tolerance_in": tol(t), "data_source": MOCK}
          for n in open_ids for c, t in sorted(req_caps[n])]),
        ("mock_bid.csv",
         [{k: b[k] for k in ["bid_id", "notice_id", "uei", "bid_date", "bid_amount",
                             "bid_status", "data_source"]} for b in bids]),
    ]
    print("\nRows written to data/processed/:")
    for name, rows in outputs:
        write_csv(name, list(rows[0].keys()), rows)
        print(f"  {name:<46} {len(rows):>5}")


if __name__ == "__main__":
    main()
