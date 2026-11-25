"""
Generate the MOCK data for the supplier-matching side of the project (issue #19).

The public SAM.gov data has no field for required certifications or capabilities,
and there is no public data on what small shops are certified for or bid on.
So these tables are synthetic. Every row has data_source = 'MOCK'.

Usage (from the repo root, virtual environment active):
    python etl/generate_mock.py

What it does:
    1. Reads the real opportunity.csv, company.csv and company_sam.csv (read only).
    2. Builds fictional Massachusetts machine shops, their certifications and
       capabilities, requirements for a sample of real open opportunities,
       an ITAR flag for those opportunities, and bids.
    3. Runs built-in checks. If any check fails, nothing is written.
    4. Writes one CSV per mock table into data/processed/ (loaded by etl/load.py).

Reproducible: random.seed(42) and a fixed "as of" date (2026-11-21, the day the
opportunities were downloaded). Rows are sorted before writing, so two runs give
byte-identical files.

Rules that keep mock data honest:
    - Mock shops have fake UEIs (MOCK00000001 ...) that can never match a real UEI.
    - Shop names are invented and checked against every real company name we hold.
    - Certifications, capabilities and bids are attached to mock shops only.
    - Real CSVs are never modified. The mock ITAR flag lives in its own table.
"""
from __future__ import annotations

import csv
import random
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"

Row = dict[str, str]        # one CSV row: column name -> text value
Profile = dict[str, Any]    # one shop profile in PROFILES

SEED = 42
AS_OF = date(2026, 11, 21)  # opportunity snapshot date; "unexpired" means expires_date >= this
MOCK = "MOCK"

N_SHOPS = 80
# Open, biddable opportunities that get mock requirements, per NAICS code.
# 332721 has only 6 open, biddable opportunities in total, so it gets all 6.
OPEN_OPPS_PER_NAICS = {"332710": 12, "332721": 6, "332722": 15, "336412": 12, "336413": 15}
ITAR_SHARE = 0.25            # share of those opportunities flagged ITAR-controlled
N_CLOSED_OPPS_WITH_BIDS = 120  # past opportunities that get won/lost bids (past performance)

# A capability that NO mock shop has. Two opportunities require it, which guarantees
# at least one opportunity with zero qualified shops (needed for query 7.5).
ZERO_MATCH_CAPABILITY = "EB_WELD"

# ---------------------------------------------------------------------------
# Reference lists
# ---------------------------------------------------------------------------

# (code, name, issuing body, typical validity in months). Validity is simplified:
# real NADCAP cycles can be 12-24 months, and CMMC Level 1 is an annual self-assessment.
CERTIFICATIONS = [
    ("AS9100", "AS9100D Aerospace Quality Management System", "Accredited registrar (IAQG)", 36),
    ("ISO9001", "ISO 9001:2015 Quality Management System", "Accredited registrar", 36),
    ("ITAR_REG", "ITAR registration", "U.S. State Department (DDTC)", 12),
    ("CMMC_L1", "CMMC Level 1 (self-assessment)", "Self-assessment reported to DoD", 12),
    ("CMMC_L2", "CMMC Level 2 (third-party assessment)", "Authorized C3PAO", 36),
    ("NADCAP_HT", "Nadcap Heat Treating accreditation", "Performance Review Institute", 12),
    ("NADCAP_CP", "Nadcap Chemical Processing accreditation", "Performance Review Institute", 12),
]
VALIDITY_MONTHS = {code: months for code, _, _, months in CERTIFICATIONS}

# (code, name, category, max part size range in inches, tolerance choices in inches).
# Max part size means the largest part the shop's equipment takes (envelope, bar
# capacity, tank length). Tolerance is blank for finishing, heat treat and inspection.
CAPABILITIES = [
    ("MILL_3AX", "3-axis CNC milling", "machining", (12, 40), [0.001, 0.002, 0.005]),
    ("MILL_5AX", "5-axis CNC milling", "machining", (8, 30), [0.0005, 0.001, 0.002]),
    ("TURN_CNC", "CNC turning", "machining", (2, 16), [0.0005, 0.001, 0.002]),
    ("TURN_SWISS", "Swiss-type turning", "machining", (0.5, 1.5), [0.0002, 0.0005, 0.001]),
    ("EDM_WIRE", "Wire EDM", "machining", (8, 24), [0.0001, 0.0002, 0.0005]),
    ("EDM_SINKER", "Sinker EDM", "machining", (6, 20), [0.0005, 0.001]),
    ("GRIND", "Precision grinding", "machining", (6, 24), [0.0001, 0.0002, 0.0005]),
    ("WATERJET", "Waterjet cutting", "machining", (48, 144), [0.003, 0.005, 0.010]),
    ("THREAD_ROLL", "Thread rolling", "machining", (0.25, 1.5), [0.001, 0.002]),
    ("ANODIZE", "Anodizing", "finishing", (24, 96), None),
    ("PASSIVATE", "Passivation", "finishing", (12, 48), None),
    ("HEAT_TREAT", "Heat treating", "finishing", (12, 48), None),
    ("INSPECT_CMM", "CMM inspection", "inspection", (12, 48), None),
    ("EB_WELD", "Electron-beam welding", "joining", (12, 36), None),
]
CAPABILITY_SPECS = {code: (size, tols) for code, _, _, size, tols in CAPABILITIES}

# Shop "profiles": a realistic mix of small-shop types. naics = (usual primary, alternative).
PROFILES: dict[str, Profile] = {
    "job_shop": {"weight": 30, "naics": ["332710", "336413"],
                 "core": ["MILL_3AX", "TURN_CNC"],
                 "extras": ["MILL_5AX", "EDM_WIRE", "WATERJET", "INSPECT_CMM", "ANODIZE", "GRIND"],
                 "suffixes": ["Machine Works", "Precision", "Tool & Machine", "Machining"]},
    "swiss": {"weight": 12, "naics": ["332721", "332710"],
              "core": ["TURN_SWISS", "TURN_CNC"],
              "extras": ["INSPECT_CMM", "PASSIVATE", "GRIND", "MILL_3AX"],
              "suffixes": ["Swiss Products", "Screw Machine Products", "Precision Turning"]},
    "aero_5axis": {"weight": 20, "naics": ["336413", "332710"],
                   "core": ["MILL_5AX", "INSPECT_CMM"],
                   "extras": ["MILL_3AX", "TURN_CNC", "ANODIZE", "EDM_WIRE", "WATERJET"],
                   "suffixes": ["Aero Components", "Precision Components", "Aerospace Machining"]},
    "engine": {"weight": 8, "naics": ["336412", "332710"],
               "core": ["MILL_5AX", "GRIND"],
               "extras": ["EDM_WIRE", "EDM_SINKER", "HEAT_TREAT", "INSPECT_CMM", "TURN_CNC"],
               "suffixes": ["Turbine Components", "Precision Grinding", "Engine Components"]},
    "fastener": {"weight": 10, "naics": ["332722", "332721"],
                 "core": ["TURN_CNC", "THREAD_ROLL"],
                 "extras": ["HEAT_TREAT", "PASSIVATE", "TURN_SWISS", "INSPECT_CMM"],
                 "suffixes": ["Fastener", "Bolt & Screw", "Threaded Products"]},
}
AEROSPACE_PROFILES = {"aero_5axis", "engine"}

# Invented name stems, chosen to sound like no particular real business.
NAME_STEMS = [
    "Alderquill", "Bramblewick", "Copperfinch", "Driftmoor", "Emberwick", "Fernhallow",
    "Glimmerstone", "Hazelnook", "Ironquill", "Juniperwell", "Kestrelmoor", "Larkhaven",
    "Mosscliff", "Northvane", "Oakvane", "Pebblestream", "Quillfeather", "Ravenbrook",
    "Saltmeadow", "Thistlewood", "Umberfield", "Velvetrock", "Willowmere", "Yarrowfield",
    "Zephyrline", "Bluefinch", "Cinderfall", "Duskhollow", "Elmspire", "Foxglade",
    "Granitewing", "Inkwater", "Jadebrook", "Kettlerock", "Lanternhill", "Maplequill",
    "Owlcrest", "Pinemarrow", "Rustlewood", "Starlingford", "Quarrowind", "Brindlecove",
    "Mirthwood", "Sablecrest", "Tinderwick", "Hollowquill", "Frostmarrow", "Gildenmoor",
    "Hearthvane", "Ivoryfen", "Jasperwick", "Knollmere", "Lindenquill", "Marrowfen",
    "Nimbleford", "Orchardvane", "Plumquill", "Quartzhollow", "Rookmere", "Sorrelwick",
    "Tamarfen", "Upwindle", "Vesperbrook", "Wrenquill", "Yewhollow", "Zinniamoor",
    "Ashbramble", "Birchquill", "Cobblewick", "Dovemarrow", "Eskerfen", "Flintmere",
    "Gorsewick", "Heronquill", "Ibisford", "Kelpmoor", "Lichenvane", "Mulberrow",
    "Nettlequill", "Otterwick", "Puffinmoor", "Quincevane", "Ripplefen",
]  # at least N_SHOPS stems, so every shop gets its own
ENTITY_TYPES = ["Inc.", "LLC", "Corp.", "Co."]

# Capabilities an opportunity in each NAICS code may require.
NAICS_CAPABILITY_POOL = {
    "332710": ["MILL_3AX", "MILL_5AX", "TURN_CNC", "EDM_WIRE", "GRIND", "INSPECT_CMM", "ANODIZE"],
    "332721": ["TURN_SWISS", "TURN_CNC", "PASSIVATE", "INSPECT_CMM"],
    "332722": ["TURN_CNC", "THREAD_ROLL", "HEAT_TREAT", "PASSIVATE"],
    "336412": ["MILL_5AX", "GRIND", "EDM_WIRE", "HEAT_TREAT", "INSPECT_CMM"],
    "336413": ["MILL_5AX", "MILL_3AX", "ANODIZE", "WATERJET", "INSPECT_CMM"],
}

# ---------------------------------------------------------------------------
# Output files and columns
# ---------------------------------------------------------------------------

COMPANY_COLUMNS = ["uei", "company_name", "parent_uei", "parent_name", "cage_code", "city",
                   "state_code", "zip5", "country_code", "is_ne_prime_recipient",
                   "is_ne_subawardee", "data_source"]  # identical to company.csv
COMPANY_NAICS_COLUMNS = ["uei", "naics_code", "is_primary", "sba_small_business", "data_source"]
BID_COLUMNS = ["bid_id", "notice_id", "uei", "bid_date", "bid_amount", "outcome", "data_source"]

# file name -> (columns, sort key columns)
OUTPUTS = {
    "certification.csv": (["certification_code", "certification_name", "issuing_body",
                           "validity_months", "data_source"], ["certification_code"]),
    "capability.csv": (["capability_code", "capability_name", "category", "data_source"],
                       ["capability_code"]),
    "company_mock.csv": (COMPANY_COLUMNS, ["uei"]),
    "company_naics_mock.csv": (COMPANY_NAICS_COLUMNS, ["uei", "naics_code"]),
    "company_certification.csv": (["uei", "certification_code", "issued_date", "expires_date",
                                   "data_source"], ["uei", "certification_code"]),
    "company_capability.csv": (["uei", "capability_code", "max_part_size_in", "tolerance_in",
                                "data_source"], ["uei", "capability_code"]),
    "opportunity_cert_requirement.csv": (["notice_id", "certification_code", "data_source"],
                                         ["notice_id", "certification_code"]),
    "opportunity_capability_requirement.csv": (["notice_id", "capability_code", "data_source"],
                                               ["notice_id", "capability_code"]),
    "opportunity_itar.csv": (["notice_id", "is_itar_controlled", "data_source"], ["notice_id"]),
    "bid.csv": (BID_COLUMNS, ["bid_id"]),
}

# Real files this script must never write.
REAL_FILES = {"agency.csv", "company.csv", "company_naics.csv", "company_sam.csv",
              "contracting_office.csv", "naics_code.csv", "opportunity.csv", "psc.csv",
              "subaward.csv", "contract_award.csv", "award_transaction.csv"}



# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def read_csv(name: str) -> list[Row]:
    """Read one real CSV from data/processed/ as a list of dicts (all text)."""
    with open(DATA_DIR / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def add_months(d: date, months: int) -> date:
    """Add whole months to a date (day capped at 28 so every month is valid)."""
    years, month_index = divmod(d.month - 1 + months, 12)
    return date(d.year + years, month_index + 1, min(d.day, 28))


def parse_date(text: str) -> date:
    """'2026-11-20' or '2026-12-21 20:30:00' -> date(2026, 11, 20 / 12, 21)."""
    return date.fromisoformat(text[:10])


def normalize_name(name: str) -> str:
    """Uppercase letters and digits only, without a trailing entity type, for name comparison."""
    letters = re.sub(r"[^A-Z0-9 ]", "", name.upper())
    words = [w for w in letters.split() if w not in {"INC", "LLC", "CORP", "CO", "CORPORATION"}]
    return " ".join(words)


def weighted_choice(options: dict[str, Profile]) -> str:
    """Pick a profile name using the 'weight' of each profile."""
    names = list(options)
    return random.choices(names, weights=[options[n]["weight"] for n in names])[0]


# ---------------------------------------------------------------------------
# The mock "world": shops, certifications, capabilities, opportunity requirements
# ---------------------------------------------------------------------------

class World:
    """Everything generated so far, plus lookups used by the checks and the bid generator."""

    def __init__(self, opportunities: list[Row]) -> None:
        self.opportunity: dict[str, Row] = {r["notice_id"]: r for r in opportunities}
        self.shops: list[Row] = []
        self.shop_naics: dict[str, list[str]] = {}
        self.company_naics: list[Row] = []
        self.certs: list[Row] = []
        self.caps: list[Row] = []
        self.cert_reqs: dict[str, list[str]] = {}  # notice_id -> certification codes
        self.cap_reqs: dict[str, list[str]] = {}   # notice_id -> capability codes
        self.itar_notice_ids: list[str] = []
        self.requirement_opportunities: list[str] = []  # sorted notice_ids with requirements
        self.closed_opportunities: list[str] = sorted(
            r["notice_id"] for r in opportunities if r["is_open"] == "0" and r["is_biddable"] == "1"
        )

    # --- lookups ---------------------------------------------------------
    def shop_ueis(self) -> list[str]:
        return [s["uei"] for s in self.shops]

    def valid_certs(self, uei: str, on_date: date, ignore_expiry: bool = False) -> set[str]:
        """Certification codes the shop holds on a date (issued on/before it, not yet expired)."""
        held = set()
        for c in self.certs:
            if c["uei"] != uei or parse_date(c["issued_date"]) > on_date:
                continue
            if ignore_expiry or parse_date(c["expires_date"]) >= on_date:
                held.add(c["certification_code"])
        return held

    def shop_caps(self, uei: str) -> set[str]:
        return {c["capability_code"] for c in self.caps if c["uei"] == uei}

    def requirements_met(self, uei: str, notice_id: str, on_date: date,
                         ignore_expiry: bool = False) -> tuple[int, int]:
        """(requirements the shop meets, total requirements) for one opportunity."""
        certs = self.valid_certs(uei, on_date, ignore_expiry)
        caps = self.shop_caps(uei)
        needed_certs = self.cert_reqs.get(notice_id, [])
        needed_caps = self.cap_reqs.get(notice_id, [])
        met = sum(c in certs for c in needed_certs) + sum(c in caps for c in needed_caps)
        return met, len(needed_certs) + len(needed_caps)

    def is_qualified(self, uei: str, notice_id: str, on_date: date) -> bool:
        """True if the shop meets every certification and capability requirement on that date."""
        met, total = self.requirements_met(uei, notice_id, on_date)
        return met == total

    def has_valid_itar(self, uei: str, on_date: date) -> bool:
        """The rule the ITAR trigger (#23) enforces, checked on the bid date."""
        return "ITAR_REG" in self.valid_certs(uei, on_date)

    def bid_window(self, notice_id: str) -> tuple[date, date]:
        """Earliest and latest allowed bid_date: posted_date .. min(response deadline, AS_OF)."""
        opp = self.opportunity[notice_id]
        start = parse_date(opp["posted_date"])
        end = min(parse_date(opp["response_deadline_utc"]), AS_OF)
        return start, end


def build_reference_rows() -> tuple[list[Row], list[Row]]:
    certs = [{"certification_code": code, "certification_name": name, "issuing_body": body,
              "validity_months": str(months), "data_source": MOCK}
             for code, name, body, months in CERTIFICATIONS]
    caps = [{"capability_code": code, "capability_name": name, "category": category,
             "data_source": MOCK}
            for code, name, category, _, _ in CAPABILITIES]
    return certs, caps


def make_shop_name(stem: str, profile: Profile, real_names: set[str]) -> str:
    """An invented name (unique stem + profile suffix) that matches no real company we hold."""
    for _ in range(50):
        name = f"{stem} {random.choice(profile['suffixes'])} {random.choice(ENTITY_TYPES)}"
        if normalize_name(name) not in real_names:
            return name
    sys.exit(f"Could not make a fictional name from stem {stem!r}; replace it in NAME_STEMS.")


def make_cert(uei: str, code: str, issued: date | None = None) -> Row:
    """One certificate. Issue dates are spread so that roughly 15% are expired on AS_OF."""
    months = VALIDITY_MONTHS[code]
    if issued is None:
        latest_days_ago = int(months * 30.4 * 1.18)
        issued = AS_OF - timedelta(days=random.randint(30, latest_days_ago))
    return {"uei": uei, "certification_code": code, "issued_date": issued.isoformat(),
            "expires_date": add_months(issued, months).isoformat(), "data_source": MOCK}


def build_shop_certs(uei: str, profile_name: str, caps: list[str]) -> list[Row]:
    """1-5 certifications per shop, with realistic frequencies for small shops."""
    aerospace = profile_name in AEROSPACE_PROFILES
    rows: list[Row] = []

    # Quality system. AS9100 is built on ISO 9001 and registrars usually issue both,
    # so every AS9100 shop also gets an ISO 9001 row with the same dates.
    if random.random() < (0.85 if aerospace else 0.30):
        as9100 = make_cert(uei, "AS9100")
        rows += [as9100, make_cert(uei, "ISO9001", parse_date(as9100["issued_date"]))]
    elif random.random() < 0.85:
        rows.append(make_cert(uei, "ISO9001"))

    if random.random() < (0.55 if aerospace else 0.25):
        rows.append(make_cert(uei, "ITAR_REG"))

    # CMMC. A Level 2 shop has also met Level 1, so it gets both rows.
    roll = random.random()
    if roll < 0.15:
        rows += [make_cert(uei, "CMMC_L2"), make_cert(uei, "CMMC_L1")]
    elif roll < 0.50:
        rows.append(make_cert(uei, "CMMC_L1"))

    optional: list[Row] = []
    if "HEAT_TREAT" in caps and random.random() < 0.5:
        optional.append(make_cert(uei, "NADCAP_HT"))
    if ("ANODIZE" in caps or "PASSIVATE" in caps) and random.random() < 0.4:
        optional.append(make_cert(uei, "NADCAP_CP"))
    rows += optional[: max(0, 5 - len(rows))]  # keep at most 5 certifications

    if not rows:  # every shop holds at least one certification
        rows.append(make_cert(uei, "ISO9001"))
    return rows


def build_shop_caps(uei: str, profile: Profile) -> list[Row]:
    codes = profile["core"] + random.sample(profile["extras"], k=random.randint(1, 3))
    rows = []
    for code in codes:
        (size_lo, size_hi), tolerances = CAPABILITY_SPECS[code]
        rows.append({
            "uei": uei,
            "capability_code": code,
            "max_part_size_in": f"{random.uniform(size_lo, size_hi):.1f}",
            "tolerance_in": f"{random.choice(tolerances):.4f}" if tolerances else "",
            "data_source": MOCK,
        })
    return rows


def build_shops(world: World, real_names: set[str], ma_locations: list[tuple[str, str]]) -> None:
    stems = random.sample(NAME_STEMS, k=N_SHOPS)  # one unique stem per shop
    for i, stem in enumerate(stems, start=1):
        uei = f"MOCK{i:08d}"
        profile_name = weighted_choice(PROFILES)
        profile = PROFILES[profile_name]
        city, zip5 = random.choice(ma_locations)
        world.shops.append({
            "uei": uei, "company_name": make_shop_name(stem, profile, real_names),
            "parent_uei": "", "parent_name": "", "cage_code": "",  # no fake CAGE codes
            "city": city, "state_code": "MA", "zip5": zip5, "country_code": "USA",
            "is_ne_prime_recipient": "0", "is_ne_subawardee": "0", "data_source": MOCK,
        })

        primary, alternative = profile["naics"]
        if random.random() < 0.2:
            primary, alternative = alternative, primary
        codes = [primary] + ([alternative] if random.random() < 0.5 else [])
        world.shop_naics[uei] = codes
        for code in codes:
            world.company_naics.append({"uei": uei, "naics_code": code,
                                        "is_primary": "1" if code == primary else "0",
                                        "sba_small_business": "Y", "data_source": MOCK})

        caps = build_shop_caps(uei, profile)
        world.caps += caps
        world.certs += build_shop_certs(uei, profile_name, [c["capability_code"] for c in caps])


def build_requirements(world: World, opportunities: list[Row]) -> None:
    """Requirements for a sample of real open, biddable opportunities."""
    for naics, count in OPEN_OPPS_PER_NAICS.items():
        pool = sorted(r["notice_id"] for r in opportunities
                      if r["is_open"] == "1" and r["is_biddable"] == "1" and r["naics_code"] == naics)
        for notice_id in random.sample(pool, k=min(count, len(pool))):
            caps = random.sample(NAICS_CAPABILITY_POOL[naics], k=random.randint(1, 3))
            if naics.startswith("3364") or random.random() < 0.4:
                certs = ["AS9100"]
            else:
                certs = ["ISO9001"]
            roll = random.random()
            if roll < 0.10:
                certs.append("CMMC_L2")
            elif roll < 0.55:
                certs.append("CMMC_L1")
            if "HEAT_TREAT" in caps and random.random() < 0.5:
                certs.append("NADCAP_HT")
            if ("ANODIZE" in caps or "PASSIVATE" in caps) and random.random() < 0.4:
                certs.append("NADCAP_CP")
            world.cert_reqs[notice_id] = certs
            world.cap_reqs[notice_id] = caps
    world.requirement_opportunities = sorted(world.cert_reqs)

    # ITAR-controlled opportunities always require an ITAR registration.
    n_itar = round(ITAR_SHARE * len(world.requirement_opportunities))
    world.itar_notice_ids = sorted(random.sample(world.requirement_opportunities, k=n_itar))
    for notice_id in world.itar_notice_ids:
        world.cert_reqs[notice_id].append("ITAR_REG")

    # Plant the zero-match case: the first sampled 336412 and 336413 opportunities
    # also require a capability that no shop has.
    for naics in ("336412", "336413"):
        first = next(n for n in world.requirement_opportunities
                     if world.opportunity[n]["naics_code"] == naics)
        world.cap_reqs[first].append(ZERO_MATCH_CAPABILITY)


# ---------------------------------------------------------------------------
# Bids (Rohan, #19)
# ---------------------------------------------------------------------------

# Invented contract size per NAICS (whole dollars). Fasteners are small buys;
# engine and airframe parts are larger. Bids on one opportunity cluster around one value.
BID_VALUE_RANGE = {
    "332710": (5_000, 150_000),
    "332721": (2_000, 60_000),
    "332722": (1_000, 40_000),
    "336412": (25_000, 900_000),
    "336413": (10_000, 500_000),
}
PAST_BIDS_PER_OPP = (2, 5)        # each closed opportunity gets 2-5 bids
PENDING_BID_COUNTS = [0, 1, 2, 3, 4]
PENDING_BID_WEIGHTS = [2, 3, 3, 2, 1]
SHARE_WITH_MOCK_WINNER = 0.65     # the rest were won by a company outside our mock shops
SHARE_LOWEST_BID_WINS = 0.75      # DoD often buys on price, but not always
NAICS_MATCH_WEIGHT = 4            # shops registered in the opportunity's NAICS bid more often
QUALIFIED_WEIGHT = 4              # qualified shops bid more often than partial matches


def random_date_in(start: date, end: date) -> date:
    """A random date from start to end, inclusive."""
    return start + timedelta(days=random.randint(0, (end - start).days))


def has_usable_window(world: World, notice_id: str) -> bool:
    """True if the opportunity has both dates and the window is not empty."""
    opp = world.opportunity[notice_id]
    if not opp["posted_date"] or not opp["response_deadline_utc"]:
        return False
    start, end = world.bid_window(notice_id)
    return start <= end


def pick_weighted_shop(weights: dict[str, float]) -> str | None:
    """One shop UEI, chosen in proportion to its weight. None if there is no candidate."""
    if not weights:
        return None
    ueis = sorted(weights)
    return random.choices(ueis, weights=[weights[u] for u in ueis])[0]


def opportunity_value(notice_id: str, world: World) -> float:
    low, high = BID_VALUE_RANGE[world.opportunity[notice_id]["naics_code"]]
    return random.uniform(low, high)


def make_bid(notice_id: str, uei: str, bid_date: date, value: float, outcome: str) -> Row:
    """One bid row. bid_id is filled in at the end, once the order is final."""
    amount = round(value * random.uniform(0.85, 1.30))
    return {"bid_id": "", "notice_id": notice_id, "uei": uei, "bid_date": bid_date.isoformat(),
            "bid_amount": str(amount), "outcome": outcome, "data_source": MOCK}


def generate_past_bids(world: World) -> list[Row]:
    """Won/lost bids on closed opportunities (past performance for query 7.6)."""
    # 19 closed opportunities are missing a date or closed before they were posted,
    # so no bid date fits inside their window. Sample from the rest.
    usable = [n for n in world.closed_opportunities if has_usable_window(world, n)]
    chosen = random.sample(usable, k=min(N_CLOSED_OPPS_WITH_BIDS, len(usable)))
    rows: list[Row] = []
    for notice_id in sorted(chosen):
        naics = world.opportunity[notice_id]["naics_code"]
        weights = {u: NAICS_MATCH_WEIGHT if naics in world.shop_naics[u] else 1
                   for u in world.shop_ueis()}
        value = opportunity_value(notice_id, world)
        start, end = world.bid_window(notice_id)
        opp_bids = []
        for _ in range(random.randint(*PAST_BIDS_PER_OPP)):
            uei = pick_weighted_shop(weights)
            del weights[uei]  # a shop bids at most once per opportunity
            opp_bids.append(make_bid(notice_id, uei, random_date_in(start, end), value, "lost"))

        if random.random() < SHARE_WITH_MOCK_WINNER:
            if random.random() < SHARE_LOWEST_BID_WINS:
                winner = min(opp_bids, key=lambda b: int(b["bid_amount"]))
            else:
                winner = random.choice(opp_bids)
            winner["outcome"] = "won"
        rows += opp_bids
    return rows


def generate_pending_bids(world: World) -> list[Row]:
    """Pending bids on the open opportunities that have requirements."""
    rows: list[Row] = []
    for notice_id in world.requirement_opportunities:
        start, end = world.bid_window(notice_id)
        value = opportunity_value(notice_id, world)
        is_itar = notice_id in world.itar_notice_ids
        already_bid: list[str] = []
        for _ in range(random.choices(PENDING_BID_COUNTS, weights=PENDING_BID_WEIGHTS)[0]):
            bid_date = random_date_in(start, end)  # date first, then the shops allowed on it
            weights: dict[str, float] = {}
            for uei in world.shop_ueis():
                if uei in already_bid:
                    continue
                if is_itar and not world.has_valid_itar(uei, bid_date):
                    continue  # the ITAR trigger would reject this bid
                met, total = world.requirements_met(uei, notice_id, bid_date)
                if met == total:
                    weights[uei] = QUALIFIED_WEIGHT
                elif met > 0:
                    weights[uei] = 1  # partial matches sometimes bid anyway
            uei = pick_weighted_shop(weights)
            if uei is None:
                continue
            already_bid.append(uei)
            rows.append(make_bid(notice_id, uei, bid_date, value, "pending"))
    return rows


def generate_bids(world: World) -> list[Row]:
    """Generate the mock bids (Rohan, #19). Returns a list of dicts with BID_COLUMNS.

    Columns (all values are strings):
        bid_id       "1", "2", ... in the order you create the rows
        notice_id    a real opportunity.notice_id
        uei          a mock shop UEI (world.shop_ueis())
        bid_date     "YYYY-MM-DD"
        bid_amount   positive whole dollars, e.g. "48250"
        outcome      "won", "lost" or "pending"
        data_source  "MOCK"

    1. Past bids (past performance for query 7.6):
       - Pick N_CLOSED_OPPS_WITH_BIDS (120) opportunities with
         random.sample(world.closed_opportunities, ...). That list is already sorted.
       - Give each 2-5 bids from DIFFERENT mock shops. Prefer shops whose NAICS codes
         (world.shop_naics[uei]) include the opportunity's naics_code
         (world.opportunity[notice_id]["naics_code"]).
       - outcome is "won" or "lost". At most ONE "won" per opportunity, and leave some
         opportunities with no mock winner (the real winner may not be in our data).

    2. Current bids on the 60 open opportunities with requirements
       (world.requirement_opportunities):
       - 0-4 bids each, outcome "pending".
       - Mostly from shops where world.is_qualified(uei, notice_id, bid_date) is True.

    3. bid_date: pick a date inside world.bid_window(notice_id), which returns
       (posted_date, min(response deadline, AS_OF)).

    4. ITAR rule (the trigger in #23 enforces it on NEW.bid_date):
       if notice_id is in world.itar_notice_ids, every bidder must pass
       world.has_valid_itar(uei, bid_date). Pick the bid date first, then the shops.

    5. bid_amount is invented. Use a plausible range by NAICS, e.g. smaller for
       fasteners (332722) and larger for aircraft parts (336412, 336413).

    6. Reproducibility: use only the `random` module (already seeded with 42) and
       loop over sorted lists, never over sets.

    When you run `python etl/generate_mock.py`, check_bids() lists anything that
    breaks these rules and nothing is written until all checks pass.
    """
    bids = generate_past_bids(world) + generate_pending_bids(world)
    for i, bid in enumerate(bids, start=1):
        bid["bid_id"] = str(i)
    return bids


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

class Checks:
    """Collects check results so every failure is reported at once."""

    def __init__(self) -> None:
        self.failures: list[str] = []

    def require(self, condition: bool, message: str) -> None:
        print(f"  {'ok  ' if condition else 'FAIL'}  {message}")
        if not condition:
            self.failures.append(message)


def check_world(world: World, real_ueis: set[str], real_names: set[str], checks: Checks) -> None:
    shops = world.shop_ueis()
    shop_set = set(shops)
    checks.require(len(shops) == N_SHOPS and len(shop_set) == N_SHOPS, f"{N_SHOPS} unique mock shops")
    checks.require(all(re.fullmatch(r"MOCK\d{8}", u) for u in shops), "every mock UEI looks like MOCK########")
    checks.require(not shop_set & real_ueis, "no mock UEI appears in the real company data")
    mock_names = {normalize_name(s["company_name"]) for s in world.shops}
    checks.require(not mock_names & real_names, "no mock shop name matches a real company name")
    checks.require(len(mock_names) == N_SHOPS, "every mock shop name is unique")
    checks.require(all(s["state_code"] == "MA" for s in world.shops), "every mock shop is in Massachusetts")

    certs_per_shop = {u: sum(c["uei"] == u for c in world.certs) for u in shops}
    checks.require(all(1 <= n <= 5 for n in certs_per_shop.values()), "every shop holds 1-5 certifications")
    checks.require(all(world.shop_caps(u) for u in shops), "every shop has at least one capability")
    checks.require({c["uei"] for c in world.certs + world.caps} <= shop_set,
                   "certifications and capabilities belong to mock shops only")
    expired = sum(parse_date(c["expires_date"]) < AS_OF for c in world.certs)
    checks.require(expired >= 1, f"some certifications are expired ({expired} of {len(world.certs)})")
    checks.require(all(ZERO_MATCH_CAPABILITY not in world.shop_caps(u) for u in shops),
                   f"no shop has {ZERO_MATCH_CAPABILITY} (planted zero-match capability)")

    open_biddable = {n for n, r in world.opportunity.items() if r["is_open"] == "1" and r["is_biddable"] == "1"}
    reqs = world.requirement_opportunities
    checks.require(len(reqs) == sum(OPEN_OPPS_PER_NAICS.values()), f"{len(reqs)} opportunities have requirements")
    checks.require(set(reqs) <= open_biddable, "requirements are only on real open, biddable opportunities")
    checks.require(all(world.cert_reqs[n] and world.cap_reqs[n] for n in reqs),
                   "every such opportunity requires at least one certification and one capability")
    checks.require(all(("ITAR_REG" in world.cert_reqs[n]) == (n in world.itar_notice_ids) for n in reqs),
                   f"exactly the {len(world.itar_notice_ids)} ITAR-controlled opportunities require ITAR_REG")

    qualified = {n: [u for u in shops if world.is_qualified(u, n, AS_OF)] for n in reqs}
    zero = [n for n in reqs if not qualified[n]]
    partial = sum(0 < world.requirements_met(u, n, AS_OF)[0] < world.requirements_met(u, n, AS_OF)[1]
                  for n in reqs for u in shops)
    blocked_by_expiry = sum(world.requirements_met(u, n, AS_OF, ignore_expiry=True)[0]
                            == world.requirements_met(u, n, AS_OF, ignore_expiry=True)[1]
                            and not world.is_qualified(u, n, AS_OF)
                            for n in reqs for u in shops)
    checks.require(len(zero) >= 1, f"at least one opportunity has zero qualified shops ({len(zero)})")
    checks.require(partial >= 1, f"some shops meet some but not all requirements ({partial} shop-opportunity pairs)")
    checks.require(blocked_by_expiry >= 1,
                   f"some shops would qualify except for an expired certification ({blocked_by_expiry} pairs)")
    with_match = len(reqs) - len(zero)
    checks.require(with_match >= len(reqs) // 2,
                   f"at least half the opportunities have a qualified shop ({with_match} of {len(reqs)})")
    itar_with_match = sum(bool(qualified[n]) for n in world.itar_notice_ids)
    checks.require(itar_with_match >= 1,
                   f"at least one ITAR opportunity has a qualified shop ({itar_with_match}), for the trigger demo")

    counts = sorted(len(q) for q in qualified.values())
    print(f"        qualified shops per opportunity: min {counts[0]}, median {counts[len(counts) // 2]}, max {counts[-1]}")


def check_bids(world: World, bids: list[Row], checks: Checks) -> None:
    """Rules for generate_bids(). See its docstring."""
    shops = set(world.shop_ueis())
    reqs = set(world.requirement_opportunities)
    closed = set(world.closed_opportunities)
    itar = set(world.itar_notice_ids)

    checks.require(all(list(b) == BID_COLUMNS for b in bids), f"every bid has exactly the columns {BID_COLUMNS}")
    ids = [b.get("bid_id", "") for b in bids]
    checks.require(ids == [str(i) for i in range(1, len(bids) + 1)], 'bid_id runs "1", "2", ... in order')
    checks.require(all(b.get("data_source") == MOCK for b in bids), "every bid is MOCK")
    checks.require(all(b.get("uei") in shops for b in bids), "every bidder is a mock shop")
    checks.require(all(b.get("notice_id") in world.opportunity for b in bids), "every bid is on a real opportunity")
    pairs = [(b.get("notice_id"), b.get("uei")) for b in bids]
    checks.require(len(pairs) == len(set(pairs)), "no shop bids twice on the same opportunity")
    checks.require(all(b.get("outcome") in {"won", "lost", "pending"} for b in bids), "outcome is won, lost or pending")
    checks.require(all((b.get("outcome") == "pending") == (b.get("notice_id") in reqs) for b in bids),
                   "pending bids are on the open opportunities with requirements; won/lost on others")
    checks.require(all(b.get("notice_id") in closed for b in bids if b.get("outcome") in {"won", "lost"}),
                   "won/lost bids are on closed (is_open = 0), biddable opportunities")
    winners: dict[str, int] = {}
    for b in bids:
        if b.get("outcome") == "won":
            winners[b["notice_id"]] = winners.get(b["notice_id"], 0) + 1
    checks.require(all(n == 1 for n in winners.values()), "at most one won bid per opportunity")
    outcomes = {b.get("outcome") for b in bids}
    checks.require({"won", "lost"} <= outcomes, "there are both won and lost bids")
    checks.require(all(b.get("bid_amount", "").isdigit() and int(b["bid_amount"]) > 0 for b in bids),
                   "bid_amount is a positive whole number")

    def in_window(b: Row) -> bool:
        try:
            start, end = world.bid_window(b["notice_id"])
            return start <= date.fromisoformat(b["bid_date"]) <= end
        except (KeyError, ValueError):
            return False

    checks.require(all(in_window(b) for b in bids), "every bid_date is inside world.bid_window()")

    def itar_ok(b: Row) -> bool:
        try:
            return world.has_valid_itar(b["uei"], date.fromisoformat(b["bid_date"]))
        except (KeyError, ValueError):
            return False

    checks.require(all(itar_ok(b) for b in bids if b.get("notice_id") in itar),
                   "every bid on an ITAR opportunity comes from a shop with valid ITAR on the bid date")


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def write_csv(filename: str, rows: list[Row]) -> None:
    if filename in REAL_FILES:
        sys.exit(f"Refusing to overwrite the real file {filename}.")
    columns, sort_keys = OUTPUTS[filename]

    def sort_key(row: Row) -> tuple[str, ...]:
        # bid_id is numeric text; zero-pad it so "10" sorts after "9"
        return tuple(row[k].zfill(10) if k == "bid_id" else row[k] for k in sort_keys)

    with open(DATA_DIR / filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(rows, key=sort_key))
    print(f"  {filename:42s} {len(rows):>5,} rows")


def main() -> None:
    random.seed(SEED)

    opportunities = read_csv("opportunity.csv")
    companies = read_csv("company.csv")
    sam = read_csv("company_sam.csv")
    real_ueis = {c["uei"] for c in companies} | {s["uei"] for s in sam}
    real_names = {normalize_name(n) for n in
                  [c["company_name"] for c in companies] + [c["parent_name"] for c in companies]
                  + [s["sam_legal_name"] for s in sam] if n}
    # Real Massachusetts town/ZIP pairs (towns only, never a street or a company).
    ma_locations = sorted({(c["city"], c["zip5"]) for c in companies
                           if c["state_code"] == "MA" and c["city"] and c["zip5"]})

    world = World(opportunities)
    cert_ref, cap_ref = build_reference_rows()
    build_shops(world, real_names, ma_locations)
    build_requirements(world, opportunities)
    # Bids come last, so changes to the bid code never change the tables above.
    bids = generate_bids(world)

    print("Checks")
    checks = Checks()
    check_world(world, real_ueis, real_names, checks)
    if bids:
        check_bids(world, bids, checks)
    else:
        print("  WARN  generate_bids() returned no rows (TODO for Rohan, #19); bid.csv not written")
    if checks.failures:
        sys.exit(f"\n{len(checks.failures)} check(s) failed; no files were written.")

    print("\nWriting data/processed/")
    write_csv("certification.csv", cert_ref)
    write_csv("capability.csv", cap_ref)
    write_csv("company_mock.csv", world.shops)
    write_csv("company_naics_mock.csv", world.company_naics)
    write_csv("company_certification.csv", world.certs)
    write_csv("company_capability.csv", world.caps)
    write_csv("opportunity_cert_requirement.csv",
              [{"notice_id": n, "certification_code": c, "data_source": MOCK}
               for n, codes in world.cert_reqs.items() for c in codes])
    write_csv("opportunity_capability_requirement.csv",
              [{"notice_id": n, "capability_code": c, "data_source": MOCK}
               for n, codes in world.cap_reqs.items() for c in codes])
    write_csv("opportunity_itar.csv",
              [{"notice_id": n, "is_itar_controlled": "1" if n in world.itar_notice_ids else "0",
                "data_source": MOCK} for n in world.requirement_opportunities])
    if bids:
        write_csv("bid.csv", bids)
    print("Done.")


if __name__ == "__main__":
    main()
