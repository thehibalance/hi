#!/usr/bin/env python3
"""
HI. — HUMAN Scoring Engine v2.1
Merges the measured signals in RUBRIC.md into HUMAN dimension scores.

Follows HUMAN_Grade_Methodology_Spec v1.2.0. See SPEC.md for canonical sub-signal names.
3 gates: Dimensions, Evidence, Momentum (gate logic from v1.1.0; unchanged in v1.2.0).
Floor rule (v1.2.1): any HUMAN dimension < 42 caps composite at 50.
Defaults: All sub-signals default to 50 (neutral) when no data is available.
Rounding: down unless decimal is .6 or higher (whole numbers only).

Key fixes in v2.1:
  - 3-gate system (Score, Balance, Integrity) replaces 10-gate system
  - All defaults set to 50 (neutral) — no generous defaults
  - HW.1 humanwashing now industry-normalized (4x industry median, not flat $2M)
  - CDP non-disclosure penalty only for companies with >$1B revenue or >10K employees
  - Glassdoor confidence weighted by review count
  - AHI weights aligned with spec v1.1
"""

import json, math, os, re, sys
from pathlib import Path

# Canonical names for companies known by multiple names
CANONICAL_NAMES = {
    # Tech
    "google": "Alphabet Inc.",
    "alphabet": "Alphabet Inc.",
    "amazon": "Amazon.com, Inc.",
    "amazon.com": "Amazon.com, Inc.",
    "meta": "Meta Platforms, Inc.",
    "meta platforms": "Meta Platforms, Inc.",
    "facebook": "Meta Platforms, Inc.",
    "microsoft": "Microsoft Corporation",
    "apple": "Apple Inc.",
    # Consumer
    "coca-cola": "Coca-Cola Company",
    "coca cola": "Coca-Cola Company",
    "the coca-cola": "Coca-Cola Company",
    "coca-cola company (the)": "Coca-Cola Company",
    "pepsi": "PepsiCo, Inc.",
    "pepsico": "PepsiCo, Inc.",
    "walmart": "Walmart Inc.",
    "starbucks": "Starbucks Corporation",
    "mcdonald's": "McDonald's Corporation",
    "mcdonalds": "McDonald's Corporation",
    "nike": "Nike, Inc.",
    "disney": "Walt Disney Company",
    "the walt disney": "Walt Disney Company",
    "walt disney": "Walt Disney Company",
    "walt disney company (the)": "Walt Disney Company",
    "walt disney co": "Walt Disney Company",
    # Finance
    "jpmorgan": "JPMorgan Chase & Co.",
    "jp morgan": "JPMorgan Chase & Co.",
    "jp morgan chase": "JPMorgan Chase & Co.",
    "jpmorgan chase": "JPMorgan Chase & Co.",
    "goldman sachs": "Goldman Sachs Group, Inc.",
    "the goldman sachs group": "Goldman Sachs Group, Inc.",
    "bank of america": "Bank of America Corporation",
    "wells fargo": "Wells Fargo & Company",
    "morgan stanley": "Morgan Stanley",
    # Healthcare
    "johnson & johnson": "Johnson & Johnson",
    "johnson and johnson": "Johnson & Johnson",
    "j&j": "Johnson & Johnson",
    "pfizer": "Pfizer, Inc.",
    "unitedhealth": "UnitedHealth Group Incorporated",
    "unitedhealth group": "UnitedHealth Group Incorporated",
    # Defense
    "lockheed martin": "Lockheed Martin Corporation",
    "boeing": "Boeing Company",
    "the boeing": "Boeing Company",
    "boeing company (the)": "Boeing Company",
    # Retail
    "target": "Target Corporation",
    "home depot": "Home Depot, Inc.",
    "the home depot": "Home Depot, Inc.",
    "home depot, inc. (the)": "Home Depot, Inc.",
    "costco": "Costco Wholesale Corporation",
    "costco wholesale": "Costco Wholesale Corporation",
    # Auto
    "general motors": "General Motors Company",
    "ford": "Ford Motor Company",
    "ford motor": "Ford Motor Company",
    # Energy
    "nextera energy": "NextEra Energy, Inc.",
    "chevron": "Chevron Corporation",
    "exxon": "Exxon Mobil Corporation",
    "exxon mobil": "Exxon Mobil Corporation",
    "exxonmobil": "Exxon Mobil Corporation",
    # Other
    "dr. bronner's": "Dr. Bronner's",
    "dr bronner": "Dr. Bronner's",
    "at&t": "AT&T Inc.",
    "procter & gamble": "Procter & Gamble Company",
    "procter and gamble": "Procter & Gamble Company",
    "the procter & gamble": "Procter & Gamble Company",
}

# HI-PATCH:industry-calibration:v130
# Calibrated from the scored universe (n=633 with RPE), Sept 2026. The median
# company in each industry scores 65 by construction. Previous values were
# invented and off by up to 2.9x, which flagged 39 companies as humanwashing in
# error (KO, CPB, SYY, BMY...). See FINDING-industry-rpe-miscalibration.md
INDUSTRY_RPE_MEDIANS = {
    # Recomputed from the scored universe by recalibrate_medians.py.
    # The median company in each industry scores 65 on H.1 by construction.
    # Regenerate whenever the universe or the SIC mapping changes.
    "tech": 380265,   # n=177
    "finance": 735992,   # n=90
    "energy": 1174206,   # n=57
    "retail": 342863,   # n=52
    "reit": 3156000,   # n=43
    "healthcare": 335645,   # n=42
    "manufacturing": 374602,   # n=38
    "food": 429906,   # n=34
    "hospitality": 251909,   # n=15
    "chemicals": 922786,   # n=14
    "transportation": 213536,   # n=14
    "materials": 463524,   # n=14
    "apparel": 447389,   # n=11
    # provisional - fewer than 10 companies with RPE data
    "telecom": 920304,   # n=7
    "auto": 298165,   # n=5
    "mining": 609479,   # n=5
    "construction": 672929,   # n=5
    "media": 262376,   # n=4
    "realestate": 206123,   # n=3
    # No "default" key on purpose: an unknown industry has no credible peer
    # baseline, so H.1 returns no-data rather than dividing by a fiction.
}

# v1.7.1-industry-classification: applied 20260423-085434
# HI-PATCH:sic3:v131
# Two-digit SIC is too coarse in two places, and both were costing real accuracy.
#
# SIC 28 is chemicals AND pharma AND consumer products. Mapped whole to
# "healthcare", it scored 16 industrial-chemical companies (DOW, DD, CF, MOS,
# IFF) against a pharma baseline 2-4x too low. Measured: 283 pharma 348,774 /
# 284 soap+cosmetics 373,397 / industrial chemicals 955,571.
#
# SIC 67 lumped 53 REITs in with banks. REITs run ~2.8x the bank median
# revenue-per-employee, and 28 of the 53 were floor-capped at composite 50
# as a direct result. Near-zero headcount is the REIT business model, not a
# humanity signal.
SIC3_TO_INDUSTRY = {
    "283": "healthcare",   # pharmaceutical preparations
    # 284 (soap/cosmetics: PG, CL, CLX, EL) stays in healthcare. Measured at
    # 373,397 vs healthcare 332,814 - close enough to share a baseline. The
    # label reads wrong to a user, but that needs display and peer-group to be
    # two fields, not a 5-company category that trips the floor rule.
    "280": "chemicals", "281": "chemicals", "282": "chemicals",
    "285": "chemicals", "286": "chemicals", "287": "chemicals", "289": "chemicals",
    "679": "reit",         # real estate investment trusts
}

SIC_TO_INDUSTRY = {
    # Technology / electronics (SIC 35-38, 73)
    "35": "tech", "36": "tech", "38": "tech", "73": "tech",
    # Defense / aerospace (SIC 37 split — auto in 371x, defense/aerospace in 372x-379x)
    # Note: SIC 37 prefix matches both; weapons detection in HARM_DATA catches the real defense cos.
    "37": "manufacturing",
    # Telecom, energy, utilities
    "48": "telecom", "49": "energy",
    # Retail (SIC 52-59 except 58 which is food service)
    "52": "retail", "53": "retail", "54": "retail", "56": "retail", "57": "retail", "59": "retail",
    "50": "retail", "51": "retail",
    # Finance (SIC 60-64)
    "60": "finance", "61": "finance", "62": "finance", "63": "finance", "64": "finance", "67": "finance",
    # Food & beverage (SIC 20-21, food service 58)
    "20": "food", "21": "food", "58": "food",
    # Healthcare / pharma (SIC 28 chemicals/pharma, 80 health services)
    "28": "healthcare", "80": "healthcare", "87": "healthcare",
    # Energy (SIC 13 oil/gas extraction, 29 refining)
    "13": "energy", "29": "energy",
    # Media / entertainment (SIC 27 publishing, 78 motion pictures, 79 amusement)
    "27": "media", "78": "media",
    # v1.7.1: Corrections + new categories
    "45": "transportation",  # was "defense" — SIC 45xx is Transportation by Air
    "40": "transportation",  # rail transport
    "41": "transportation",  # passenger transit
    "42": "transportation",  # motor freight / trucking (ODFL)
    "44": "transportation",  # water transport / cruises (CCL, RCL, NCLH)
    "47": "transportation",  # transportation services
    "55": "auto",            # auto dealers (5500 series)
    "30": "apparel",         # rubber/plastic footwear (Nike)
    "31": "apparel",         # leather goods
    "23": "apparel",         # apparel manufacturing
    "79": "hospitality",     # amusement / casinos (Wynn, LVS)
    "70": "hospitality",     # hotels (Hilton, Marriott)
    "72": "services",        # personal services (Cintas industrial laundry)
    "76": "services",        # repair services
    "81": "services",        # legal services
    "82": "services",        # education
    "86": "services",        # membership organizations
    "89": "services",        # miscellaneous services
    # v1.3.0: heavy industry. 77 companies were falling through to "default"
    # and scored against a fictional 350,000 baseline. Mapped from SEC's own
    # sic_description, not from guessing at two-digit codes.
    "10": "mining", "14": "mining",
    "33": "materials", "26": "materials", "32": "materials", "24": "materials",
    "34": "manufacturing", "39": "manufacturing", "22": "manufacturing", "25": "manufacturing",
    "15": "construction", "16": "construction", "17": "construction",
    "65": "realestate", "75": "transportation", "46": "energy", "01": "food",
    # (end v1.7.1)
}

# Sub-signal keys whose value for the company being scored came from an industry constant
# rather than from evidence about that company. Reset at the top of score_company().
#
# v1.4.0 established the rule one layer up: aggregate_collected.py refuses any sub-signal whose
# source starts with "Industry", because an industry default is not evidence. The engine's own
# internal constants were never held to the same rule -- it generated them and then counted them
# as real data. Measured across 1,046 companies, that was 1.78 sub-signals per company, and moved
# the published median coverage from an honest 5/19 to 7/19.
INDUSTRY_DERIVED = set()
# Values produced by the absence of data rather than by an industry table. The
# v1.6.0 rule excluded industry priors from coverage but tested `v != 50`, so a
# default of 85 (M.3, no legal record found) or 90 (N.5) sailed through and was
# counted as evidence for years. A number is not a measurement because it is not 50.
ABSENCE_DERIVED = set()
# measured by source 2026-12-16: sub-signals whose value came from a confirmed measurement, whatever the number.
# A ratio equal to its group median scores exactly 50 and is still a measurement. Cleared with the two above.
MEASURED_BY_SOURCE = set()


def get_industry(sic_code):
    # v1.12.2: unknown is not a category — the same rule the next line states.
    if not sic_code: return None
    # v1.3.1: 3-digit first, then 2-digit. None if neither - an unmapped SIC
    # is unknown, not a category.
    s = str(sic_code)
    return SIC3_TO_INDUSTRY.get(s[:3]) or SIC_TO_INDUSTRY.get(s[:2])

def _rpe_score(industry_median, rpe):
    """H.1 revenue-per-employee. H.1 peers 2026-12-04 (decided by Aaron).

    50 + 15 * log2(median / rpe): each doubling of employees per dollar of revenue relative to the peer
    median is worth 15 points, and the median company scores 50 like every other neutral value (was 65).
    The ratio is clipped to [0.25, 4], so a real extreme is scored at the scale's edge (20 or 80) instead
    of being withheld.
    """
    if not rpe or rpe <= 0 or not industry_median:
        return 50
    r = min(max(industry_median / rpe, 0.25), 4.0)
    return round(clamp(50 + 15 * math.log2(r)), 1)


# H.1 peers 2026-12-04: peer groups are Kenneth French's 30 industries, read from the published definitions file
# (Siccodes30.zip, "Download industry definitions", 30 Industry Portfolios page), not typed here.
_FF30 = None
_YAHOO_RPE = None
_FF30_MEDIANS = None
H1_MIN_RPE = 10_000          # below this revenue per employee the company is pre-revenue: not scored
H1_INPUT_AGREEMENT = 2.5     # H.1 input check v3 (headcount and revenue): SEC and Yahoo headcount and revenue per employee must agree within this factor
H1_MIN_GROUP = 8             # a peer group needs this many companies, else the all-company median


def _load_ff30(path="data/reference/Siccodes30.txt"):
    global _FF30
    import re
    if _FF30 is None:
        _FF30 = []
        cur = None
        for line in Path(path).read_text(errors="ignore").splitlines():
            m = re.match(r"^\s*(\d{1,2})\s+(\S+)\s+(.*\S)\s*$", line)
            r = re.match(r"^\s*(\d{4})-(\d{4})", line)
            if r and cur:
                _FF30.append((int(r.group(1)), int(r.group(2)), cur))
            elif m and not r:
                cur = m.group(2)
    return _FF30


def ff30_name(code):
    """Name shown for a Fama-French 30 group. The groups are theirs; the names in GROUP_NAMES are ours (2026-12-26), because
    theirs mislead here: "Beer & Liquor" holds Coca-Cola and "Business Services" holds software. Others are verbatim."""
    if code in GROUP_NAMES:
        return GROUP_NAMES[code]
    global _FF30_NAMES
    if _FF30_NAMES is None:
        import re as _re
        _FF30_NAMES = {}
        for line in Path("data/reference/Siccodes30.txt").read_text(errors="ignore").splitlines():
            m = _re.match(r"^\s*(\d{1,2})\s+(\S+)\s+(.*\S)\s*$", line)
            if m and not _re.match(r"^\s*\d{4}-\d{4}", line):
                _FF30_NAMES[m.group(2)] = m.group(3)
    return _FF30_NAMES.get(code) if code else None


_FF30_NAMES = None
GROUP_NAMES = {
    "Beer": "Beverages", "Smoke": "Tobacco", "Games": "Entertainment and Recreation", "Books": "Publishing",
    "Hlth": "Healthcare and Pharmaceuticals", "Cnstr": "Construction and Building Materials", "Steel": "Steel and Metals",
    "FabPr": "Industrial Machinery", "Autos": "Autos and Trucks", "Carry": "Aerospace, Ships and Railroad Equipment", "Mines": "Mining",
    "Oil": "Oil and Gas", "Telcm": "Telecom and Media", "Servs": "Software and Business Services", "BusEq": "Technology Equipment",
    "Paper": "Paper and Packaging", "Meals": "Restaurants and Hotels", "Fin": "Banking, Insurance and Real Estate", "Other": "Other Industries",
}


def ff30_group(sic):
    """Fama-French 30 short name for a SIC code; 'Other' for anything not listed, as the file defines it."""
    try:
        s = int(str(sic).strip()[:4])
    except (TypeError, ValueError):
        return None
    for lo, hi, name in _load_ff30():
        if lo <= s <= hi:
            return name
    return "Other"


def _hc_value(h):
    """SEC/Yahoo headcount as a number, whether stored as 167000 or {"value": 167000}."""
    v = (h or {}).get("headcount")
    if isinstance(v, dict):
        v = v.get("value")
    return float(v) if isinstance(v, (int, float)) and v > 0 else None


def _load_yahoo_rpe(path="data/yahoo/all_companies.json"):
    """H.1 input check v2 (headcount): ticker -> Yahoo's headcount (currency-free, unlike revenue per employee)."""
    global _YAHOO_RPE
    if _YAHOO_RPE is None:
        _YAHOO_RPE = {}
        try:
            raw = json.load(open(path))
            rows = raw if isinstance(raw, list) else (raw.get("companies") or list(raw.values()))
            for r in rows:
                if isinstance(r, dict) and r.get("ticker"):
                    h = r.get("h_signals") or {}
                    v = _hc_value(h)
                    rp = h.get("revenue_per_employee")
                    _YAHOO_RPE[str(r["ticker"]).upper()] = (v, float(rp) if isinstance(rp, (int, float)) and rp > 0 else None)
        except Exception:
            pass
    return _YAHOO_RPE


_WORKER_COUNTS = None


def _load_worker_counts(path="data/gov/worker_counts.json"):
    """ticker -> the worker count its annual report states, part-time included (worker counts 2026-12-28)."""
    global _WORKER_COUNTS
    if _WORKER_COUNTS is None:
        try:
            _WORKER_COUNTS = json.load(open(path))["companies"]
        except (OSError, ValueError, KeyError):
            _WORKER_COUNTS = {}
    return _WORKER_COUNTS


def with_worker_count(ticker, h, m):
    """h_signals with the annual report's worker count in place of Yahoo's, and sales per worker recomputed from it.

    Yahoo counts full-time workers only for some companies: it gave Burlington 17,495 where its report says 83,309
    (2026-12-28). A company whose report leaves a large seasonal staff out of its count gets no sales per worker.
    """
    w = _load_worker_counts().get(str(ticker or "").upper())
    if not w:
        return h
    if not w.get("n"):
        return {**(h or {}), "revenue_per_employee": None}
    rev = (m or {}).get("revenue")
    rpe = round(rev / w["n"]) if isinstance(rev, (int, float)) and rev > 0 else None
    return {**(h or {}), "headcount": {"value": w["n"], "end": w.get("as_of"), "source": "annual report"}, "revenue_per_employee": rpe}


_SEC_REVENUE_SOURCE = None


def _load_sec_revenue_source(path="data/sec/all_companies.json"):
    """ticker -> m_signals.revenue_source ("SEC" / "Yahoo fallback" / None), read once. H.1 input check v5."""
    global _SEC_REVENUE_SOURCE
    if _SEC_REVENUE_SOURCE is None:
        _SEC_REVENUE_SOURCE = {}
        try:
            raw = json.load(open(path))
        except (OSError, ValueError):
            raw = []
        rows = raw.get("companies", []) if isinstance(raw, dict) else raw
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and r.get("ticker"):
                _SEC_REVENUE_SOURCE[str(r["ticker"]).upper()] = (r.get("m_signals") or {}).get("revenue_source")
    return _SEC_REVENUE_SOURCE



def _rpe_inputs_ok(ticker, rpe, headcount=None):
    """True when the ratio is a measurement: not pre-revenue, and SEC's headcount is not contradicted by
    Yahoo's by more than 3x (H.1 input check v2 (headcount); revenue is not compared because the two files differ in currency
    and period)."""
    if not rpe or rpe < H1_MIN_RPE:
        return False
    # H.1 input check v5 2026-12-15: the revenue must be one SEC filed. A Yahoo-filled revenue compared
    # with Yahoo is Yahoo agreeing with itself, and an untagged revenue is not a confirmation either.
    if _load_sec_revenue_source().get(str(ticker or "").upper()) != "SEC":
        return False
    y_hc, y_rpe = _load_yahoo_rpe().get(str(ticker or "").upper(), (None, None))
    # H.1 input check v4 2026-12-14: a missing Yahoo value is not a confirmation. Before, it skipped the comparison
    # and passed (Dec 11: Yahoo had 421 companies, ~600 were measured on SEC alone). A.1 and A.3 use this check too.
    if not (y_hc and y_rpe):
        return False
    w = _load_worker_counts().get(str(ticker or "").upper())
    if w and w.get("n") and headcount == w["n"]:
        # The count comes from the annual report and has been checked, so only the sales still need a second source.
        f = rpe * headcount / (y_rpe * y_hc)
        return 1 / H1_INPUT_AGREEMENT <= f <= H1_INPUT_AGREEMENT
    # H.1 input check v3 (headcount and revenue): both inputs are compared; either disagreeing means the ratio is not a measurement.
    for mine, theirs in ((headcount, y_hc), (rpe, y_rpe)):
        if mine and theirs:
            f = mine / theirs
            if f > H1_INPUT_AGREEMENT or f < 1 / H1_INPUT_AGREEMENT:
                return False
    return True


# H.1 research share 2026-12-22: a company that spends half its revenue or more on research is staffed for research, not
# for its sales, so revenue per employee does not describe it. Both figures are SEC's, for the same fiscal year; otherwise the rule is not
# applied. The half is HI Grade's judgement.
H1_MAX_RESEARCH_SHARE = 0.5


def _research_share(sec_m):
    """R&D expense / revenue for one fiscal year, else None."""
    m = sec_m or {}
    rd, rev, end = m.get("rd_expense"), m.get("revenue"), m.get("rd_period_end")
    if not (isinstance(rd, (int, float)) and isinstance(rev, (int, float)) and rd > 0 and rev > 0):
        return None
    return rd / rev if end and end == m.get("revenue_period_end") else None


def _ff30_median_for(sic, path="data/sec/all_companies.json"):
    """(group, median revenue per employee of the group's companies whose inputs pass), computed once per run."""
    global _FF30_MEDIANS
    if _FF30_MEDIANS is None:
        groups = {}
        everyone = []
        try:
            raw = json.load(open(path))
            rows = raw if isinstance(raw, list) else (raw.get("companies") or list(raw.values()))
        except Exception:
            rows = []
        for rec in rows:
            if not isinstance(rec, dict):
                continue
            h_ = with_worker_count(rec.get("ticker"), rec.get("h_signals") or {}, rec.get("m_signals"))
            rpe_ = h_.get("revenue_per_employee")
            sic_ = (rec.get("n_signals") or {}).get("sic", "")
            if not isinstance(rpe_, (int, float)) or not _rpe_inputs_ok(rec.get("ticker"), rpe_, _hc_value(h_)):
                continue
            g = ff30_group(sic_)
            if g:
                groups.setdefault(g, []).append(float(rpe_))
            everyone.append(float(rpe_))
        med = lambda v: sorted(v)[len(v) // 2] if len(v) % 2 else sum(sorted(v)[len(v) // 2 - 1:len(v) // 2 + 1]) / 2
        overall = med(everyone) if everyone else None
        _FF30_MEDIANS = {"_all": (overall, len(everyone))}
        for g, v in groups.items():
            _FF30_MEDIANS[g] = (med(v), len(v)) if len(v) >= H1_MIN_GROUP else (overall, len(v))
        print("  H.1 peer medians (Fama-French 30, revenue per employee; * = fewer than "
              f"{H1_MIN_GROUP}, all-company median used): "
              + ", ".join(f"{g} ${m / 1000:.0f}K n={n}{'*' if n < H1_MIN_GROUP else ''}"
                          for g, (m, n) in sorted(_FF30_MEDIANS.items()) if m))
    g = ff30_group(sic)
    if not g:
        return None, None
    return g, (_FF30_MEDIANS.get(g) or _FF30_MEDIANS["_all"])[0]


def clamp(v, lo=0, hi=100):
    return max(lo, min(hi, v))

def normalize(v, v_min, v_max):
    if v_max == v_min: return 50
    return clamp((v - v_min) / (v_max - v_min) * 100)

def load_source(directory, filename="all_companies.json"):
    path = Path(directory) / filename
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return []

def normalize_name(name):
    """Normalize company name for matching: strip Inc, Corp, LLC, etc."""
    n = name.lower().strip()
    for suffix in [' inc.', ' inc', ' corp.', ' corp', ' llc', ' ltd.', ' ltd',
                   ' co.', ' co', ' plc', ' sa', ' ag', ' nv', ' se',
                   ' holdings', ' group', ' international', ' company',
                   ' technologies', ' technology', ' enterprises', ' solutions',
                   ' platforms', ' (google)', ' (alphabet)', ' (facebook)',
                   ' (square)', ' (raytheon)']:
        if n.endswith(suffix):
            n = n[:-len(suffix)].strip()
    # Remove trailing punctuation
    n = n.rstrip('.,')
    return n

# ── One spelling per company (v1.8.0) ────────────────────────────────
# normalize_name() strips a fixed suffix list in one pass. That leaves SEC's
# "BANK OF AMERICA CORP /DE/" and CDP's "Bank of America Corporation" as two
# different companies: each is scored on the half of the evidence its own
# spelling matched, and the dedupe pass at the end throws one of them away.
# 94 of 1,140 companies were split this way. canon_name() strips SEC registrant
# artifacts (/DE/, /NEW/), ampersands, possessives and corporate suffixes until
# the name stops changing, so every source lands on one record.
_CANON_SUFFIXES = (" incorporated", " corporation", " international", " technologies",
                   " technology", " enterprises", " solutions", " platforms",
                   " provisions", " holdings", " holding", " group", " companies",
                   " company", " inc", " corp", " llc", " ltd", " limited", " co",
                   " plc", " sa", " ag", " nv", " se", " s")

# A name that reduces to one of these is not an identity — "American International
# Group" must never collide with "American Airlines". These get no name key.
_CANON_TOO_GENERIC = {"american", "united", "general", "national", "first", "global",
                      "standard", "continental", "pacific", "atlantic", "new", "the",
                      "premier", "allied", "universal"}


def canon_name(name):
    n = (name or "").lower().strip()
    n = re.sub(r"/[a-z]{2,4}/", " ", n)          # SEC registrant artifacts: /DE/, /NEW/, /MA/
    n = n.replace("&", " ")
    n = re.sub(r"[,.\-'\"()\[\]/]", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    if n.startswith("the "):
        n = n[4:]
    n = re.sub(r"\band\b", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    changed = True
    while changed:
        changed = False
        for s in _CANON_SUFFIXES:
            if n.endswith(s):
                rest = n[: -len(s)].strip()
                if rest:
                    n, changed = rest, True
                    break
    return "" if n in _CANON_TOO_GENERIC else n


def _otc_foreign(t):
    """5-letter OTC lines for foreign issuers end in F (foreign ordinary) or Y (ADR)."""
    t = (t or "").upper()
    return len(t) == 5 and t[-1] in ("F", "Y")


def _prefer_ticker(current, candidate):
    """Sony files with the SEC as SNEJF and trades as SONY; Honda as HNDAF and HMC. Once
    both records are one company, the primary listing is what the API, the extension and
    the app look up, so it wins. Otherwise precedence is unchanged: later source wins."""
    c = (candidate or "").strip()
    if not c:
        return current
    if not current:
        return c
    if _otc_foreign(c) and not _otc_foreign(current):
        return current
    return c


def _claim(idx, key, record):
    """Later spellings still win a shared key, except that an OTC foreign line never
    displaces a primary listing."""
    prev = idx.get(key)
    if prev is not None and _otc_foreign(record.get("ticker")) and not _otc_foreign(prev.get("ticker")):
        return
    idx[key] = record


def index_by_company(records, key="company"):
    idx = {}
    for r in records:
        name = r.get(key, "").lower().strip()
        if name: idx[name] = r
        # Also index by normalized name
        norm = normalize_name(name)
        if norm and norm != name: _claim(idx, norm, r)
        c = canon_name(name)
        if c: _claim(idx, c, r)
        ticker = r.get("ticker", "")
        if ticker: idx[f"ticker:{ticker.upper()}"] = r
    return idx

def find_match(company_name, ticker, index):
    # 1. Exact name match
    result = index.get(company_name.lower().strip())
    if result: return result
    # 2. Normalized name match
    norm = normalize_name(company_name)
    result = index.get(norm)
    if result: return result
    # 2b. Canonical name match (v1.8.0): one spelling per company across sources
    c = canon_name(company_name)
    if c:
        result = index.get(c)
        if result: return result
    # 3. Ticker match (most reliable cross-source link)
    if ticker:
        result = index.get(f"ticker:{ticker.upper()}")
        if result: return result
    # No partial/substring matching — too many false positives
    return None


# ── HRC & DEI data (Pass 2D Tier 0 wiring per API_SHOPPING_LIST) ──────
# Authoritative external sources for U.3 Relational Integrity:
#   HRC Corporate Equality Index — LGBTQ+ workplace inclusion
#   Disability:IN Disability Equality Index — disability workplace inclusion

_HRC_INDEX = None  # {ticker: cei_score, ...}  # lazy-loaded
_DEI_INDEX = None  # {ticker: dei_score, ...}  # lazy-loaded
_HRC_NAME_INDEX = None
_DEI_NAME_INDEX = None

# ── B Corp data (Pass 3 Tier 0 wiring — certification-grounded) ──────
# B Lab Certified B Corporations: authoritative third-party social/environmental
# performance verification. B Impact score >=80 required for certification.
# Maps to: M.5 (Stakeholder Governance), U.3 (Relational Integrity), A.4 (Product Lifecycle)
_BCORP_INDEX = None  # {ticker: record, ...}
_BCORP_NAME_INDEX = None  # {name_lower: record, ...}

# ── Fair Trade data (Pass 3 Tier 0 wiring — supply chain integrity) ──
# Fair Trade USA + Fairtrade International: rigorous supply chain certification
# ensuring fair compensation, safe working conditions, and traceability.
# Maps to: M.3 (Market Ethics — supply chain), A.4 (Product Lifecycle)
_FAIRTRADE_INDEX = None
_FAIRTRADE_NAME_INDEX = None

# ── USDA Organic data (Pass 3 Tier 0 wiring — federal agricultural certification) ──
# USDA Organic: federal standard for organic food/fiber/livestock. No synthetic
# inputs, no GMOs, soil health requirements, documented traceability.
# Maps to: A.3 (Land & Habitat), A.4 (Product Lifecycle), M.3 (Market Ethics)
_USDA_ORGANIC_INDEX = None
_USDA_ORGANIC_NAME_INDEX = None

# ── Climate Neutral data (Pass 3 Tier 0 wiring — carbon accounting certification) ──
# Climate Neutral / The Climate Label: annual measurement + offset of cradle-to-customer
# greenhouse gas emissions (Scope 1, 2, 3) with reduction plans.
# Maps to: A.1 (Energy & Emissions), A.4 (Product Lifecycle)
_CLIMATE_NEUTRAL_INDEX = None
_CLIMATE_NEUTRAL_NAME_INDEX = None

# ── 1% for the Planet data (Pass 3 Tier 0 wiring — revenue-bound environmental commitment) ──
# 1% for the Planet: members pledge 1%+ of annual revenue to environmental nonprofits,
# verified annually. Founded by Patagonia's Yvon Chouinard in 2002.
# Maps to: A.1 (Energy & Emissions), M.5 (Stakeholder Governance)
_ONE_PERCENT_INDEX = None
_ONE_PERCENT_NAME_INDEX = None


def _load_inclusion_data():
    """Load HRC and DEI score indexes from pipeline output. Idempotent."""
    global _HRC_INDEX, _DEI_INDEX, _HRC_NAME_INDEX, _DEI_NAME_INDEX
    if _HRC_INDEX is not None and _DEI_INDEX is not None:
        return
    _HRC_INDEX, _DEI_INDEX = {}, {}
    _HRC_NAME_INDEX, _DEI_NAME_INDEX = {}, {}
    
    # HRC
    hrc_path = Path("data/hrc/all_companies.json")
    if hrc_path.exists():
        try:
            for r in json.load(open(hrc_path)):
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _HRC_INDEX[t] = r.get("cei_score")
                if n: _HRC_NAME_INDEX[n] = r.get("cei_score")
        except Exception:
            pass
    
    # DEI
    dei_path = Path("data/dei/all_companies.json")
    if dei_path.exists():
        try:
            for r in json.load(open(dei_path)):
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _DEI_INDEX[t] = r.get("dei_score")
                if n: _DEI_NAME_INDEX[n] = r.get("dei_score")
        except Exception:
            pass


def _load_bcorp_data():
    """Load B Corp certification index from pipeline output. Idempotent."""
    global _BCORP_INDEX, _BCORP_NAME_INDEX
    if _BCORP_INDEX is not None:
        return
    _BCORP_INDEX, _BCORP_NAME_INDEX = {}, {}
    
    bcorp_path = Path("data/bcorp/all_companies.json")
    if bcorp_path.exists():
        try:
            for r in json.load(open(bcorp_path)):
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _BCORP_INDEX[t] = r
                if n: _BCORP_NAME_INDEX[n] = r
        except Exception:
            pass


def _get_bcorp_record(ticker, company_name):
    """Return B Corp record for a company if certified, else None."""
    # typed lists withheld 2026-12-02 (decided by Aaron): the pipeline re-emits a typed list, fetches nothing.
    return None
    _load_bcorp_data()
    if ticker and ticker.upper() in _BCORP_INDEX:
        return _BCORP_INDEX[ticker.upper()]
    if company_name:
        return _BCORP_NAME_INDEX.get(company_name.lower().strip())
    return None


def _score_from_bcorp(record):
    """Map B Corp tier → sub-signal contribution.
    
    B Impact Assessment ladder (per B Lab methodology):
      130+ (elite, top ~5% of B Corps)     → 90
      100-129 (strong)                     → 80
      80-99 (certified, entry-level)       → 70
      certified without public score       → 65 (minimum credible certification)
    
    Non-certified companies return None — no signal from B Corp for them.
    """
    if not record or not record.get("bcorp_certified"):
        return None
    score = record.get("bcorp_score")
    tier = record.get("bcorp_tier", "certified_unscored")
    if tier == "elite" or (score and score >= 130): return 90
    if tier == "strong" or (score and score >= 100): return 80
    if tier == "certified" or (score and score >= 80): return 70
    return 65  # certified_unscored or defensive fallback


def _load_fairtrade_data():
    """Load Fair Trade certification index from pipeline output. Idempotent."""
    global _FAIRTRADE_INDEX, _FAIRTRADE_NAME_INDEX
    if _FAIRTRADE_INDEX is not None:
        return
    _FAIRTRADE_INDEX, _FAIRTRADE_NAME_INDEX = {}, {}
    
    ft_path = Path("data/fairtrade/all_companies.json")
    if ft_path.exists():
        try:
            for r in json.load(open(ft_path)):
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _FAIRTRADE_INDEX[t] = r
                if n: _FAIRTRADE_NAME_INDEX[n] = r
        except Exception:
            pass


def _get_fairtrade_record(ticker, company_name):
    """Return Fair Trade record for a company if certified, else None."""
    # typed lists withheld 2026-12-02 (decided by Aaron): the pipeline re-emits a typed list, fetches nothing.
    return None
    _load_fairtrade_data()
    if ticker and ticker.upper() in _FAIRTRADE_INDEX:
        return _FAIRTRADE_INDEX[ticker.upper()]
    if company_name:
        return _FAIRTRADE_NAME_INDEX.get(company_name.lower().strip())
    return None


def _score_from_fairtrade(record):
    """Map Fair Trade tier → sub-signal contribution.
    
    Tier ladder (matching Fair Trade USA partner categories):
      full (entire company or 100% product line certified)   → 85
      partial (specific product lines certified)             → 70
      licensed (documented sourcing program)                 → 65
    
    Non-certified companies return None.
    """
    if not record or not record.get("fairtrade_certified"):
        return None
    tier = record.get("fairtrade_tier", "partial")
    if tier == "full": return 85
    if tier == "partial": return 70
    if tier == "licensed": return 65
    return 65


def _load_usda_organic_data():
    """Load USDA Organic certification index from pipeline output. Idempotent."""
    global _USDA_ORGANIC_INDEX, _USDA_ORGANIC_NAME_INDEX
    if _USDA_ORGANIC_INDEX is not None:
        return
    _USDA_ORGANIC_INDEX, _USDA_ORGANIC_NAME_INDEX = {}, {}
    
    usda_path = Path("data/usda_organic/all_companies.json")
    if usda_path.exists():
        try:
            for r in json.load(open(usda_path)):
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _USDA_ORGANIC_INDEX[t] = r
                if n: _USDA_ORGANIC_NAME_INDEX[n] = r
        except Exception:
            pass


def _get_usda_organic_record(ticker, company_name):
    """Return USDA Organic record for a company if certified, else None."""
    # typed lists withheld 2026-12-02 (decided by Aaron): the pipeline re-emits a typed list, fetches nothing.
    return None
    _load_usda_organic_data()
    if ticker and ticker.upper() in _USDA_ORGANIC_INDEX:
        return _USDA_ORGANIC_INDEX[ticker.upper()]
    if company_name:
        return _USDA_ORGANIC_NAME_INDEX.get(company_name.lower().strip())
    return None


def _score_from_usda_organic(record):
    """Map USDA Organic tier → sub-signal contribution.
    
    Tier ladder:
      100_percent (entire company/product organic)     → 85
      made_with (70-94% organic)                       → 70
      ingredients (specific ingredients organic)       → 60
    
    Non-certified return None.
    """
    if not record or not record.get("usda_organic_certified"):
        return None
    tier = record.get("usda_organic_tier", "ingredients")
    if tier == "100_percent": return 85
    if tier == "made_with": return 70
    if tier == "ingredients": return 60
    return 60


def _load_climate_neutral_data():
    """Load Climate Neutral certification index. Idempotent."""
    global _CLIMATE_NEUTRAL_INDEX, _CLIMATE_NEUTRAL_NAME_INDEX
    if _CLIMATE_NEUTRAL_INDEX is not None:
        return
    _CLIMATE_NEUTRAL_INDEX, _CLIMATE_NEUTRAL_NAME_INDEX = {}, {}
    
    cn_path = Path("data/climate_neutral/all_companies.json")
    if cn_path.exists():
        try:
            for r in json.load(open(cn_path)):
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _CLIMATE_NEUTRAL_INDEX[t] = r
                if n: _CLIMATE_NEUTRAL_NAME_INDEX[n] = r
        except Exception:
            pass


def _get_climate_neutral_record(ticker, company_name):
    """Return Climate Neutral record if certified, else None."""
    # typed lists withheld 2026-12-02 (decided by Aaron): the pipeline re-emits a typed list, fetches nothing.
    return None
    _load_climate_neutral_data()
    if ticker and ticker.upper() in _CLIMATE_NEUTRAL_INDEX:
        return _CLIMATE_NEUTRAL_INDEX[ticker.upper()]
    if company_name:
        return _CLIMATE_NEUTRAL_NAME_INDEX.get(company_name.lower().strip())
    return None


def _score_from_climate_neutral(record):
    """Climate Neutral gives a single certification tier (not scored sub-tiers like B Corp).
    Currently-certified → 80, lapsed → 65 (was certified, monitor).
    """
    if not record or not record.get("climate_neutral_certified"):
        return None
    status = record.get("status", "certified")
    if status == "certified": return 80
    if status == "lapsed": return 65
    return 80


def _load_one_percent_data():
    """Load 1% for the Planet membership index. Idempotent."""
    global _ONE_PERCENT_INDEX, _ONE_PERCENT_NAME_INDEX
    if _ONE_PERCENT_INDEX is not None:
        return
    _ONE_PERCENT_INDEX, _ONE_PERCENT_NAME_INDEX = {}, {}
    
    op_path = Path("data/one_percent/all_companies.json")
    if op_path.exists():
        try:
            for r in json.load(open(op_path)):
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _ONE_PERCENT_INDEX[t] = r
                if n: _ONE_PERCENT_NAME_INDEX[n] = r
        except Exception:
            pass


def _get_one_percent_record(ticker, company_name):
    """Return 1% for the Planet record if member, else None."""
    # typed lists withheld 2026-12-02 (decided by Aaron): the pipeline re-emits a typed list, fetches nothing.
    return None
    _load_one_percent_data()
    if ticker and ticker.upper() in _ONE_PERCENT_INDEX:
        return _ONE_PERCENT_INDEX[ticker.upper()]
    if company_name:
        return _ONE_PERCENT_NAME_INDEX.get(company_name.lower().strip())
    return None


def _score_from_one_percent(record):
    """1% for the Planet tier → sub-signal contribution.
    
    Full-company membership is structurally strongest (all revenue subject to pledge).
    Brand-level is specific brand only. Product line is single product minimum.
    
      full_company   → 80
      brand_level    → 70
      product_line   → 60
    """
    if not record or not record.get("one_percent_member"):
        return None
    tier = record.get("tier", "full_company")
    if tier == "full_company": return 80
    if tier == "brand_level": return 70
    if tier == "product_line": return 60
    return 70


def _get_hrc_score(ticker, company_name):
    # typed lists withheld 2026-12-02 (decided by Aaron): the pipeline re-emits a typed list, fetches nothing.
    return None
    _load_inclusion_data()
    if ticker and ticker.upper() in _HRC_INDEX:
        return _HRC_INDEX[ticker.upper()]
    if company_name:
        return _HRC_NAME_INDEX.get(company_name.lower().strip())
    return None


def _get_dei_score(ticker, company_name):
    # typed lists withheld 2026-12-02 (decided by Aaron): the pipeline re-emits a typed list, fetches nothing.
    return None
    _load_inclusion_data()
    if ticker and ticker.upper() in _DEI_INDEX:
        return _DEI_INDEX[ticker.upper()]
    if company_name:
        return _DEI_NAME_INDEX.get(company_name.lower().strip())
    return None


# ── Harm Documentation data (Pass 4 — public-record harm penalties) ──────
# Documents publicly verifiable harm to penalize M dimension.
# Principle: "Humans can still choose."
# - Sugar/alcohol/tobacco-as-product/gambling: NO penalty (consumer choice)
# - Hidden risk, deception, weapons: PENALTY (no consent possible)
# Maps to: M.3 (Market Ethics) + M.4 (Product Ethics)

_HARM_INDEX = None
_HARM_NAME_INDEX = None

def _load_harm_data():
    """Load harm documentation index from pipeline output. Idempotent."""
    global _HARM_INDEX, _HARM_NAME_INDEX
    if _HARM_INDEX is not None:
        return
    _HARM_INDEX, _HARM_NAME_INDEX = {}, {}

    harm_path = Path("data/harm/all_companies.json")
    if harm_path.exists():
        try:
            data = json.load(open(harm_path))
            companies = data.get("companies", []) if isinstance(data, dict) else data
            for r in companies:
                t = (r.get("ticker") or "").upper().strip()
                n = (r.get("company") or "").lower().strip()
                if t: _HARM_INDEX[t] = r
                if n: _HARM_NAME_INDEX[n] = r
        except Exception:
            pass


def _get_harm_record(ticker, company_name):
    _load_harm_data()
    if ticker and ticker.upper() in _HARM_INDEX:
        return _HARM_INDEX[ticker.upper()]
    if company_name:
        cn = company_name.lower().strip()
        if cn in _HARM_NAME_INDEX:
            return _HARM_NAME_INDEX[cn]
        for k, v in _HARM_NAME_INDEX.items():
            if cn and len(cn) > 5 and len(k) > 5 and (cn in k or k in cn):
                return v
    return None


def compute_harm_penalty(ticker, company_name=""):
    """Compute Harm Documentation penalty — applies to M dimension only."""
    record = _get_harm_record(ticker, company_name)
    if not record:
        return {
            "has_harm": False,
            "penalties": {"M": 0},
            "flags": [],
            "sources": []
        }
    # v1.2y-evidence-fixes: flatten "details" sub-dict if present for consistent API
    # Weapons companies (GD, NOC) may store rubric data nested under "details"
    details = record.get("details", {})
    return {
        "has_harm": True,
        "penalties": {"M": record.get("penalty_M_total", 0)},
        "flags": record.get("flags", []),
        "sources": (record.get("sources") or details.get("sources", []))[:3],
        "settlement_5yr": record.get("settlement_total_5yr") or details.get("settlement_total_5yr", 0),
        "deaths_attributed": record.get("deaths_attributed") or details.get("deaths_attributed", 0),
        "concealment_findings": record.get("concealment_findings") or details.get("concealment_findings", []),
        "remediation_status": record.get("remediation_status") or details.get("remediation_status", "active"),
        "review_date": record.get("review_date") or details.get("review_date", "")
    }


# ═══ HEARTBEAT DECAY PENALTY (v1.2.1) ══════════════════════════════════
# Critical Heartbeat decay → H dimension penalty. Severe cases trip the
# floor rule (any dim < 42 → cap at 50), naturally pulling decaying
# companies below the HUMAN 100 cutoff. Mirrors compute_harm_penalty
# architecture so the score itself reflects active human cost — no
# separate index-level filter required.

DECAY_PENALTIES = {
    "stable":   0,
    "watch":    0,
    "warning": -10,
    "critical": -25,
}

_HEARTBEAT_INDEX = None


def _load_heartbeat_data():
    """Lazy-load heartbeats.json into a ticker-keyed index.

    Source file is a LIST of records, each with a "ticker" key. We build
    a dict for O(1) lookups. Mirrors the _load_harm_data + _HARM_INDEX
    pattern used for HD records.
    """
    global _HEARTBEAT_INDEX
    if _HEARTBEAT_INDEX is not None:
        return
    _HEARTBEAT_INDEX = {}
    heartbeat_file = Path("data/heartbeat/heartbeats.json")
    if heartbeat_file.exists():
        try:
            data = json.load(open(heartbeat_file))
            if isinstance(data, list):
                for entry in data:
                    if isinstance(entry, dict) and entry.get("ticker"):
                        _HEARTBEAT_INDEX[entry["ticker"].upper()] = entry
        except Exception:
            pass


def compute_decay_penalty(ticker):
    """Compute Heartbeat decay penalty — applies to H dimension only.

    Mirrors compute_harm_penalty (HD on M). Critical decay is intended
    to push H below 42, tripping the composite floor and capping at 50,
    so the score itself reflects "company is actively bleeding humanity
    right now" without needing a separate HUMAN 100 exclusion filter.
    """
    if not ticker:
        return {"has_decay": False, "decay_level": "stable", "penalties": {"H": 0}}

    _load_heartbeat_data()
    entry = _HEARTBEAT_INDEX.get(ticker.upper(), {})
    decay_level = "stable"
    if isinstance(entry, dict):
        decay_level = entry.get("decay_level", "stable")
    penalty = DECAY_PENALTIES.get(decay_level, 0)
    return {
        "has_decay": decay_level in ("warning", "critical"),
        "decay_level": decay_level,
        "penalties": {"H": penalty},
    }


def _score_from_inclusion_tier(tier_score):
    """Map HRC CEI / DEI score to U.3 contribution using tier structure.
    
    HRC tiers (per HRC methodology):
      100 = Equality 100 Award (top)
      90-99 = high performer
      80-89 = notable improvement
      <80 = participant but behind
    
    DEI tiers: score 100, 90, or 80 are publicly listed tiers.
    
    Rubric ladder for U.3 contribution (each tier grounded in source tier):
      100 → 85  (Equality 100 / Best Place to Work)
      90-99 → 75
      80-89 → 65
      60-79 → 50 (baseline for participants)
      <60 → 40
    """
    if tier_score is None:
        return None
    if tier_score >= 100: return 85
    if tier_score >= 90: return 75
    if tier_score >= 80: return 65
    if tier_score >= 60: return 50
    return 40


# ── Dimension Scoring ─────────────────────────────────────────────────

def score_h_dimension(sec_h, job_data, industry, patents=None, sic=None, ticker=None, sec_m=None):
    scores = {}
    sources_used = []

    rpe = sec_h.get("revenue_per_employee")
    displacement = sec_h.get("displacement_signal")
    # H.1 peers 2026-12-04 (decided by Aaron): the peer median is the Fama-French 30 group's real median, computed
    # from the data each run; the typed INDUSTRY_RPE_MEDIANS table is no longer read.
    peer_group, industry_median = _ff30_median_for(sic)
    _med_ok = industry_median is not None
    _inputs_ok = _rpe_inputs_ok(ticker, rpe, _hc_value(sec_h))
    ai_ratio = job_data.get("h_signals", {}).get("ai_ratio") if job_data else None

    # v1.14.0: ONE ratio, ONE domain, for both sub-signals that read it.
    #
    # H.1 and H.3 are two functions of industry_median / rpe and correlated at 0.944 —
    # one measurement published twice. PR #46 gave H.3 a declared domain and left H.1
    # scoring the same companies it refused to score. Measured: every one of the 26
    # companies H.1 published at exactly 100 had a ratio outside [0.25, 4]. CPT sits at
    # ratio 1,500 (revenue per employee ~$2,104), TGTX at 881 (~$381, a pre-revenue
    # biotech). Outside the domain the ratio stops measuring the construct, and that is
    # true of both functions of it or neither.
    #
    # The three lines below were H.3's, computed in its own block. They are hoisted here
    # unchanged so both read the same test. v1.3.0's comment is the rule being applied:
    # "no credible industry baseline -> skip the RPE term entirely, rather than deriving
    # a 'human decision depth' from a fictional peer group." A ratio of 881 is a
    # fictional peer group arrived at from the other direction.
    #
    # The `industry_median = 350000` fallback that used to sit here is gone. Its comment
    # said it was retained only for rpe_ratio below; PR #46 rewrote that line to guard on
    # _med_ok, which orphaned it. All six uses of industry_median were enumerated before
    # deleting it — every consumer guards.
    RPE_RATIO_LO, RPE_RATIO_HI = 0.25, 4.0
    rpe_ratio = (industry_median / max(rpe, 1)) if (rpe and _med_ok) else None
    # H.1 peers 2026-12-04: an extreme ratio is a measurement (scored, clipped in _rpe_score); only bad inputs are withheld.
    _ratio_ok = rpe_ratio is not None and _inputs_ok and (_research_share(sec_m) or 0) < H1_MAX_RESEARCH_SHARE
    if _ratio_ok:   # measured by source 2026-12-16: on the group median it scores 50 and is measured
        MEASURED_BY_SOURCE.add("H.1")

    # v1.14.0: the branch condition is `_ratio_ok`, not `rpe`. An RPE that exists but
    # whose ratio to its industry median is outside the declared domain is not a
    # measurement, so it is neither scored nor blended.
    #
    # `if _med_ok else 50` is gone from both _rpe_score calls: _ratio_ok is only true
    # when rpe_ratio is not None, which requires both `rpe` and `_med_ok`. The guard was
    # unreachable under the new condition.
    #
    # An out-of-domain company that ALSO has a JOB_DATA entry falls through to the
    # Jobs-only branch, exactly as a company with no RPE already does. That is
    # deliberate: whether an authored table should count as evidence at all is a separate
    # and larger decision (30 of 30 'Strong'/'Verified' rows cite one), and this change
    # does not pre-empt it. This only stops an uncredible RATIO from being scored.
    if _ratio_ok and ai_ratio is not None:
        rpe_score = _rpe_score(industry_median, rpe)
        ai_score = job_data["h_signals"].get("adjusted_score", 50)
        scores["H.1"] = round(rpe_score * 0.5 + ai_score * 0.5, 1)
        sources_used.extend(["SEC", "Jobs"])
    elif _ratio_ok:
        scores["H.1"] = _rpe_score(industry_median, rpe)
        sources_used.append("SEC")
    elif ai_ratio is not None:
        scores["H.1"] = job_data["h_signals"].get("adjusted_score", 50)
        sources_used.append("Jobs")
    else:
        # No credible ratio and no other input: withheld, not invented.
        scores["H.1"] = 50
        ABSENCE_DERIVED.add("H.1")

    # H.2 Craft — an editorial prior, declared as one (v1.9.0).
    #
    # This table is a judgment about where hands-on human work still carries the output:
    # food service and healthcare high, tech and telecom low. It is not measured, and it
    # is not currently measurable — so H.2 always stays in INDUSTRY_DERIVED and never
    # counts toward a company's coverage or confidence.
    #
    # A BLS wage-vs-national adjustment used to sit here, inert since nothing wrote the
    # field it read. It was removed rather than connected, for two reasons. It moved the
    # score by only about +/-8 points on a base of 40-70 while claiming full coverage
    # credit, which would have re-admitted an industry constant as evidence. And wages
    # measure the opposite construct: Information earns ~1.44x the total-private average
    # and Leisure/Hospitality ~0.64x, so a wage-derived H.2 would rank tech as high-craft
    # and food service as low-craft. That is a different sub-signal wearing this one's name.
    #
    # What would ground it: BLS OEWS occupational mix by industry (share of employment in
    # hands-on and skilled-trade occupations), or O*NET routine-task-intensity aggregated
    # to industry. Both measure the composition of the work rather than its pay.
    # See claude/FINDING-h2-wages-are-not-craft.md.
    craft_defaults = {"food": 65, "manufacturing": 60, "healthcare": 70, "defense": 55,
                      "auto": 55, "retail": 45, "tech": 40, "finance": 45,
                      "media": 55, "telecom": 40, "energy": 50, "default": 50}
    INDUSTRY_DERIVED.add("H.2")
    if "Industry" not in sources_used: sources_used.append("Industry")
    # 2026-12-01: H.2 withheld (decided by Aaron: "the most transparent"). craft_defaults is a
    # hand-set table of seven industry values (tech and telecom 40, below the floor line; healthcare
    # 70) and measured no company. Clean 50, ABSENCE_DERIVED, until a source measures craft.
    scores["H.2"] = 50
    INDUSTRY_DERIVED.discard("H.2")
    ABSENCE_DERIVED.add("H.2")
    
    # H.3 Human Decision Depth — deterministic heuristic
    # More humans per $B revenue = more human decisions. Deeper org = more human judgment.
    h3 = 50
    h3_sources = []
    # v1.3.0: no credible industry baseline -> H.3 skips the RPE term entirely,
    # rather than deriving a 'human decision depth' from a fictional peer group.
    # v1.13.0: the RPE term is recentred and given a declared domain.
    #
    # The old scale was `clamp(40 + rpe_ratio * 30)`, and its comment said "Range: ~40-70
    # from RPE alone". That holds only while the ratio is at or below 1 — only for companies
    # ABOVE their industry median. Measured across 641 companies, the median ratio is
    # exactly 1.000, because the median of median/rpe over the population that DEFINES the
    # median is 1. So the typical company scored 40 + 30 = 70, twenty points above neutral,
    # by arithmetic rather than by measurement. And every company at or below half its
    # industry's revenue per employee clamped at 100 — 102 of 641, indistinguishable.
    #
    # The input is a ratio, so the scale is logarithmic: 2x and 0.5x sit equal distances
    # either side of neutral. The domain and the score range are the same boundary, so K
    # follows from the domain instead of being chosen separately:
    #
    #     ratio 0.25 -> 0        ratio 1 -> 50        ratio 4 -> 100
    #
    # Outside the domain the ratio stops measuring the construct. TGTX sits at ratio 881 —
    # revenue-per-employee of about $381, a pre-revenue biotech rather than a company with
    # unusually deep human decisions. A REIT with a handful of employees is at the other end
    # for the same kind of reason. 78 of 641 fall outside and get a clean 50, ABSENCE_DERIVED,
    # excluded from real_count: v1.3.0's rule generalised from "no credible baseline" to
    # "no credible ratio".
    #
    # Simulated over 1,041 published rows at 100% reproduction before shipping:
    # mean 73.3 -> ~50.9, median 71.9 -> ~51.2, at 100: 102 -> ~26. The residual pile is the
    # headcount tier and h3_industry below, which still apply. Removing h3_industry ALONE
    # raises the mean, because tech carries -8 and is 181 of 641 — v1.13.1, measured on its
    # own, as v1.12.0 said.
    # v1.14.0: rpe_ratio and _ratio_ok are computed once at the top of this function and
    # shared with H.1, which is the other function of the same ratio. Only K is H.3's own.
    H3_K = 25
    if _ratio_ok:
        # Lower revenue-per-employee = more humans in the loop = more human decisions
        import math
        h3 = clamp(50 + H3_K * math.log2(rpe_ratio))
        h3_sources.append("SEC")
    
    # Adjust by headcount — larger workforces have deeper decision chains
    headcount = sec_h.get("headcount")
    if isinstance(headcount, dict):
        headcount = headcount.get("value", 0)
    headcount = headcount or 0
    # v1.2v: defensive int coercion — some data sources return strings
    try:
        headcount = int(headcount) if not isinstance(headcount, (int, float)) else headcount
    except (ValueError, TypeError):
        headcount = 0
    if headcount:
        if headcount > 200000: h3 = min(100, h3 + 15)
        elif headcount > 50000: h3 = min(100, h3 + 10)
        elif headcount > 10000: h3 = min(100, h3 + 5)
        if "SEC" not in h3_sources: h3_sources.append("SEC")
    
    # Industry baseline — healthcare/defense require more human judgment
    h3_industry = {"healthcare": 10, "defense": 8, "food": 5, "manufacturing": 5,
                   "finance": 3, "media": 3, "auto": 0, "retail": -5,
                   "tech": -8, "telecom": -5, "energy": 0, "default": 0}
    h3 = clamp(h3 + h3_industry.get(industry, 0))
    
    # Penalty if AI displacement is high — fewer human decisions
    if displacement is not None and displacement > 20:
        h3 = clamp(h3 - displacement * 0.3)
    
    # v1.12.0: the same missing datum, handled the way H.1 already handles it.
    #
    # `if rpe and _med_ok` above is H.3's only measured input. When it is false, h3 was
    # left at its initialised 50 — and then the headcount tier and the h3_industry table
    # were added anyway, lifting it off 50 and back into real_count as evidence. 344 of
    # 1,045 companies published an H.3 built from a size bracket and a hand-authored
    # industry constant, with nothing measured underneath.
    #
    # Line 897 does this correctly for H.1: no credible median, clean 50, excluded from
    # real_count. H.3 now matches it. Precedent: v1.9.0 removed H.2's inert BLS path
    # rather than connecting it; v1.11.0 made M.3 absence-derived rather than inventing
    # a value. A score nothing measured is retired, not republished.
    # v1.13.0: the same reset now covers an out-of-domain ratio as well as a missing
    # median. A ratio of 881 is not a measurement of human decision depth.
    # 2026-11-27: H.3 is withheld for every company, not only out-of-domain ones.
    # Inside the domain, everything above is the RPE ratio again (H.1 is the other function
    # of the same ratio, v1.14.0), a size bracket, a hand-authored industry constant, or the
    # displacement signal H.5 already scores. None measures human decision depth, and the
    # ratio term counted one number twice in D_H for about half the index
    # (MEASUREMENT-coverage-rose-and-most-of-the-gain-is-one-number-counted-twice.md).
    # Clean 50, ABSENCE_DERIVED, excluded from real_count, until a source measures it. The
    # computation above is unused from here and is removed in a follow-up.
    h3 = 50
    h3_sources = []
    ABSENCE_DERIVED.add("H.3")
    scores["H.3"] = round(h3, 1)
    sources_used.extend([s for s in h3_sources if s not in sources_used])

    # v1.2x Layered: fold USPTO.H.3_adj into H.3
    # v1.12.0: an absence-derived H.3 must not be lifted off 50 by an adjustment —
    # that would re-admit it as evidence through the back door, which is the same
    # defect one line later.
    if patents and "H.3" not in ABSENCE_DERIVED:
        h3_adj = patents.get("H.3_adj", 0)
        if h3_adj != 0:
            scores["H.3"] = clamp(scores["H.3"] + h3_adj)
            if "USPTO" not in sources_used: sources_used.append("USPTO")

    displacement = sec_h.get("displacement_signal")
    job_trend = job_data.get("h_signals", {}).get("ai_hiring_trend") if job_data else None
    # H.5 withheld 2026-12-04 (decided by Aaron): 80 - (R&D% - 1,000,000/rpe) and 60 + 2*headcount change are
    # hand-built constants that mostly re-use H.1's input; they moved 15 companies. No evidence until measured.
    scores["H.5"] = 50
    ABSENCE_DERIVED.add("H.5")

    # v1.2x Layered: fold USPTO.H.5_adj into H.5

    # v1.2v UNIFORM: All 4 active sub-signals weighted equally at 0.25.
    # Restoration of original methodology design — every sub-signal in a
    # dimension contributes equally. Adjustments (USPTO patents, AHI penalty)
    # apply downstream in score_company().
    # H.4 = CEO Accountability deferred (target v1.3) per canonical spec.
    D_H = 0.25*scores["H.1"] + 0.25*scores["H.2"] + 0.25*scores["H.3"] + 0.25*scores["H.5"]
    return round_score(D_H), scores, list(set(sources_used))


_OSHA_ITA = None


def _osha_ita_record(ticker, company_name):
    """The OSHA ITA U.2 record for a company, from data/gov/osha_ita_u2_2024.json.

    Keyed by ticker, or by company name when there is no ticker, exactly as osha_ita_u2.py
    writes it, so tickerless companies never share a record. A missing file means no OSHA data
    and leaves U.2 untouched. A corrupt file raises: a silent fallback would publish the old U.2
    as though nothing were wrong.
    """
    global _OSHA_ITA
    if _OSHA_ITA is None:
        import json as _json
        from pathlib import Path as _Path
        _p = _Path(__file__).resolve().parent / "data" / "gov" / "osha_ita_u2_2024.json"
        try:
            with open(_p) as _f:
                _OSHA_ITA = _json.load(_f).get("companies", {})
        except FileNotFoundError:
            _OSHA_ITA = {}
    _t = (ticker or "").strip()
    return _OSHA_ITA.get(_t) if _t else _OSHA_ITA.get((company_name or "").strip())


# U.6 worker pay 2026-12-22 (decided by Aaron). worker_pay_u6.py writes data/gov/worker_pay.json: the median employee's pay
# each company states in its proxy statement, checked against its own CEO pay ratio, and its score against the median of
# its industry group. The CEO pay ratio is published beside it (record field "worker_pay") and is not scored.
_WORKER_PAY = None


def _worker_pay(ticker):
    """The worker pay record of a company with a verified figure, else None."""
    global _WORKER_PAY
    if _WORKER_PAY is None:
        _p = Path(__file__).resolve().parent / "data" / "gov" / "worker_pay.json"
        if _p.exists():
            with open(_p) as _f:
                _WORKER_PAY = json.load(_f).get("companies") or {}
        else:
            _WORKER_PAY = {}
    r = _WORKER_PAY.get(str(ticker or "").upper())
    if not isinstance(r, dict) or not r.get("measured") or not isinstance(r.get("u6"), (int, float)) or not 0 < r["u6"] < 100:
        return None
    return r


def _worker_pay_fact(ticker):
    r = _worker_pay(ticker)
    if r is None:
        return None
    return {"median_worker_pay": r["median_pay"], "industry_median_worker_pay": r["reference"], "compared_with": r["reference_group"],
            "ceo_pay": r["ceo_pay"], "ceo_pay_ratio": r["ceo_pay_ratio"], "filed": r["filed"], "url": r["url"]}


def score_u_dimension(sec_u, glassdoor_data, industry, subsignals=None, ticker=None, company_name=None, osha=None, dol=None, bbb=None, eeoc=None):
    scores = {}
    sources_used = []
    gd = glassdoor_data.get("u_signals", {}) if glassdoor_data else {}
    ss = subsignals or {}

    # U.1 Customer Empathy — CFPB data if available, else Glassdoor
    cfpb_u1 = ss.get("cfpb", {}).get("U.1")
    if cfpb_u1 is not None:
        scores["U.1"] = cfpb_u1
        sources_used.append("CFPB")
    elif gd.get("overall_score") is not None:
        scores["U.1"] = round(gd.get("overall_score", 50) * 0.5 + gd.get("culture_score", 50) * 0.5, 1)
        sources_used.append("Glassdoor")
    else:
        scores["U.1"] = 50

    # v1.2x Layered: fold BBB blend into U.1 (customer-facing complaints)
    if bbb is not None:
        # THIS ONE IS LIVE. CORRECTION to PR #74, which said no BBB store exists and this
        # never runs — both false. bbb is the only key in
        # data/subsignals/extended/all_extended.json carrying non-null scores: 27
        # of 306 present, and 27 companies cite BBB in their published
        # data_sources. It is the entire output of the v1.2x Layered weak-source layer.
        bbb_score = bbb.get("score") if isinstance(bbb, dict) else None
        if bbb_score is not None:
            scores["U.1"] = round(scores["U.1"] * 0.9 + bbb_score * 0.1, 1)
            if "BBB" not in sources_used: sources_used.append("BBB")

    # U.2 Worker Safety. 2026-11-28: Glassdoor no longer supplies it. A work-life rating and a
    # recommend percentage describe the workplace, not injuries, and most were last refreshed
    # in April. U.2 is withheld unless OSHA measured the company, below.
    scores["U.2"] = 50

    # v1.2x Layered: fold OSHA blend into U.2 (worker safety)
    if osha is not None:
        # Reached only via ext["osha"], which comes from the stale aggregate noted at the
        # `ext_file` load. CORRECTION to PR #74: the first version of this note blamed a
        # key-name mismatch — the store writing "osha_score" while this reads .get("score").
        # That was wrong. extended_pipelines.py writes {"score": ...}, which matches. The
        # `<source>_score` stores live in data/gov/ and are read by nothing.
        #
        # In the aggregate the engine reads, osha is present for ~300 tickers and scored for
        # ZERO, so this never fires. In the current per-ticker files, osha.score is null too.
        # The fabricated values are in the ORPHANED store: data/gov/osha_violations.json
        # holds 19 rows, ALL inspections=0 -> osha_score=100, including walmart, amazon and
        # target. Walmart has hundreds of OSHA inspections; the collector queried
        # api.dol.gov by bare lowercase name, got nothing, and scored zero as perfect.
        #
        # So the hazard is not this line. It is wiring data/gov/ into the engine, or
        # rebuilding the aggregate from a collector that adopts the same 0 -> 100 rule.
        osha_score = osha.get("score") if isinstance(osha, dict) else None
        if osha_score is not None:
            scores["U.2"] = round(scores["U.2"] * 0.85 + osha_score * 0.15, 1)
            if "OSHA" not in sources_used: sources_used.append("OSHA")

    # v1.2x Layered: fold DOL wage blend into U.2
    if dol is not None:
        # Same path as osha: present for ~300 tickers in the stale aggregate, scored for
        # zero, null in the current per-ticker files, and no DOL store exists under
        # data/gov/ either. Nothing to recover and nothing to protect against yet. When a
        # DOL collector is written, decide the absence case before connecting it.
        dol_score = dol.get("score") if isinstance(dol, dict) else None
        if dol_score is not None:
            scores["U.2"] = round(scores["U.2"] * 0.9 + dol_score * 0.1, 1)
            if "DOL" not in sources_used: sources_used.append("DOL")

    # U.2 from OSHA Form 300A, measured against BLS's rate for each establishment's own
    # industry at its own size, scored by rule C (full penalty above the industry rate, a
    # quarter of the credit below it, max 60, because a low number can also mean injuries went
    # unreported). DECISION-u2-is-scored-against-peers-at-the-same-industry-and-size.md.
    # It REPLACES the value above, whether that came from Glassdoor or the default 50. The
    # old 15% OSHA blend above never fires and runs first, so it cannot touch this value.
    _osha = _osha_ita_record(ticker, company_name)
    if _osha and str(_osha.get("status", "")).startswith("scored") and _osha.get("score") is not None:
        scores["U.2"] = float(_osha["score"])
        if "OSHA" not in sources_used:
            sources_used.append("OSHA")

    # 2026-11-28: U.2 is withheld unless OSHA measured the company: a clean 50, ABSENCE_DERIVED,
    # excluded from real_count, the rule H.3 follows since #98. This also covers the inert OSHA and
    # DOL blends above, so neither can lift a withheld value off 50.
    if not (_osha and str(_osha.get("status", "")).startswith("scored") and _osha.get("score") is not None):
        scores["U.2"] = 50
        ABSENCE_DERIVED.add("U.2")

    # U.3 Relational Integrity — authoritative inclusion sources (HRC CEI, DEI, B Corp) blend with Glassdoor.
    # Per API_SHOPPING_LIST Pass 2D T0.1/T0.2/T0.5: HRC is the recognized US authority on LGBTQ+
    # workplace inclusion; Disability:IN DEI for disability inclusion; B Corp certification
    # includes a Workers + Community assessment that's a broader inclusion signal. All use
    # published methodology. Ladder maps tier structure → U.3 contribution.
    hrc_raw = _get_hrc_score(ticker, company_name)
    dei_raw = _get_dei_score(ticker, company_name)
    bcorp_record = _get_bcorp_record(ticker, company_name)
    hrc_contrib = _score_from_inclusion_tier(hrc_raw)
    dei_contrib = _score_from_inclusion_tier(dei_raw)
    bcorp_contrib = _score_from_bcorp(bcorp_record)
    inclusion_signals = [s for s in (hrc_contrib, dei_contrib, bcorp_contrib) if s is not None]
    
    if inclusion_signals:
        # Authoritative signals present — average them for U.3.
        u3 = round(sum(inclusion_signals) / len(inclusion_signals), 1)
        if hrc_contrib is not None and "HRC CEI" not in sources_used:
            sources_used.append("HRC CEI")
        if dei_contrib is not None and "Disability:IN DEI" not in sources_used:
            sources_used.append("Disability:IN DEI")
        if bcorp_contrib is not None and "B Corp" not in sources_used:
            sources_used.append("B Corp")
        # Optional: blend in Glassdoor as tertiary signal at low weight (self-report corroboration)
        if gd.get("culture_score") is not None:
            u3 = round(u3 * 0.85 + gd["culture_score"] * 0.15, 1)
            if "Glassdoor" not in sources_used: sources_used.append("Glassdoor")
        scores["U.3"] = u3
    elif gd.get("culture_score") is not None:
        # Fallback to Glassdoor alone (self-reported, weakest source)
        scores["U.3"] = gd["culture_score"]
        if "Glassdoor" not in sources_used: sources_used.append("Glassdoor")
    else:
        scores["U.3"] = 50

    # EEOC moved to U.3 on 2026-11-27. Discrimination settlements describe relational
    # integrity, not worker safety. On U.2 they turned OSHA's measured rate into a
    # different number (Walmart: OSHA 51, published 36). The same penalty still applies
    # to M.3 elsewhere; counting one settlement in two dimensions is a separate decision.
    if eeoc is not None:
        u2_adj = eeoc.get("U.2_adj", 0) if isinstance(eeoc, dict) else 0
        if u2_adj != 0:
            scores["U.3"] = clamp(scores["U.3"] + u2_adj)
            if "EEOC" not in sources_used: sources_used.append("EEOC")

    # U.4 Simulated Empathy Detection — deterministic heuristic
    # Proxy: Glassdoor ratings + industry automation baseline + worker empathy signals
    u4 = 50
    
    # Industry baseline — some industries are inherently more automated in customer facing
    u4_industry = {"finance": 35, "tech": 38, "telecom": 32, "insurance": 30,
                   "healthcare": 65, "food": 70, "retail": 55, "hospitality": 72,
                   "manufacturing": 50, "media": 45, "apparel": 65, "auto": 50,
                   "energy": 50, "defense": 55, "default": 50}
    u4 = u4_industry.get(industry, 50)
    INDUSTRY_DERIVED.add("U.4")
    
    # Glassdoor culture + overall as empathy proxy — high scores = genuine human care
    if gd.get("culture_score") is not None and gd.get("overall_score") is not None:
        culture = gd["culture_score"]
        overall = gd["overall_score"]
        # Blend industry baseline with actual employee sentiment
        u4 = round(u4 * 0.4 + culture * 0.3 + overall * 0.3, 1)
        INDUSTRY_DERIVED.discard("U.4")
    elif gd.get("overall_score") is not None:
        u4 = round(u4 * 0.5 + gd["overall_score"] * 0.5, 1)
        INDUSTRY_DERIVED.discard("U.4")
    
    scores["U.4"] = round(clamp(u4), 1)

    # U.6 worker pay 2026-12-22: measured both ways. Exactly on the industry median is a measurement too (MEASURED_BY_SOURCE).
    _wp = _worker_pay(ticker)
    if _wp is not None:
        scores["U.6"] = round(float(_wp["u6"]), 1)
        MEASURED_BY_SOURCE.add("U.6")
        if "SEC" not in sources_used:
            sources_used.append("SEC")
    else:
        scores["U.6"] = 50
        ABSENCE_DERIVED.add("U.6")

    # v1.2v UNIFORM: all active sub-signals weighted equally; five at 0.20 since U.6 (four at 0.25 before).
    # Adjustments (EEOC, OSHA, DOL, BBB, AHI penalty) apply downstream.
    # U.5 = Moral Courage deferred (target v1.3) per canonical spec.
    # industry tables withheld 2026-12-01 (decided by Aaron, as #113 did for H.2). These values came from
    # per-industry lookup tables, not from the company, and caused 33 of the 34 A floor caps.
    # A value from a measured path is never marked INDUSTRY_DERIVED and is kept.
    for _k in ['U.4']:
        if _k in INDUSTRY_DERIVED:
            scores[_k] = 50
            INDUSTRY_DERIVED.discard(_k)
            ABSENCE_DERIVED.add(_k)
    D_U = 0.2*scores["U.1"] + 0.2*scores["U.2"] + 0.2*scores["U.3"] + 0.2*scores["U.4"] + 0.2*scores["U.6"]
    return round_score(D_U), scores, sources_used


# HIBP breaches only lower M.2 2026-12-09. A breach on record can only pull M.2 below 50; no breach on record is not measured.
HIBP_POINTS_PER_TENFOLD = 5     # points per tenfold more accounts exposed, above 1,000
HIBP_HALF_LIFE_YEARS = 5        # a breach's weight halves every 5 years
HIBP_FLOOR = 20                 # lowest M.2 a breach record can produce (same floor as H.1)


def _hibp_m2(hibp, ticker):
    """M.2 from HIBP breach records: max(20, 50 - sum 5 x log10(accounts/1000) x 0.5^(age/5))."""
    if not isinstance(hibp, dict) or hibp.get("M.2") is None:      # not verified by the collector
        return None
    raw = hibp.get("raw")
    if not (isinstance(raw, dict) and isinstance(raw.get("breaches"), list)):
        try:
            raw = json.load(open(Path("data/subsignals") / f"hibp2_{str(ticker).upper()}.json"))
        except Exception:
            return None
    by_date = {}
    for b in raw.get("breaches") or []:
        if not isinstance(b, dict):
            continue
        d = str(b.get("BreachDate") or b.get("date") or "")[:10]
        try:
            n = int(b.get("PwnCount") or b.get("pwn_count") or 0)
        except Exception:
            n = 0
        if d and n > by_date.get(d, 0):
            by_date[d] = n          # a breach re-released under a second name counts once, at its larger size
    if not by_date:
        return None
    from datetime import date as _date
    today = _date.today()
    pen = 0.0
    for d, n in by_date.items():
        try:
            y, m, dd = (int(x) for x in d.split("-"))
            age = max(0.0, (today - _date(y, m, dd)).days / 365.25)
        except Exception:
            continue
        pen += HIBP_POINTS_PER_TENFOLD * math.log10(max(n, 1000) / 1000) * 0.5 ** (age / HIBP_HALF_LIFE_YEARS)
    return round(max(HIBP_FLOOR, 50 - pen), 1)


# M.3 taxes paid 2026-12-26 (decided by Aaron). taxes_paid_m3.py writes data/gov/taxes_paid.json: income tax paid per $100 of
# profit over five years, from each company's own SEC filings, against its industry's median or the federal $21, the lower.
_TAXES_PAID = None


def _taxes_paid(ticker):
    """The taxes record of a measured company, else None."""
    global _TAXES_PAID
    if _TAXES_PAID is None:
        try:
            with open(Path(__file__).resolve().parent / "data" / "gov" / "taxes_paid.json") as _f:
                _TAXES_PAID = json.load(_f).get("companies") or {}
        except (OSError, ValueError):
            _TAXES_PAID = {}
    r = _TAXES_PAID.get(str(ticker or "").upper())
    if not isinstance(r, dict) or not r.get("measured") or not isinstance(r.get("m3"), (int, float)) or not 0 < r["m3"] < 100:
        return None
    return r


# Not yet scored since 2026-12-26 (decided by Aaron): no public source covers these for most companies, and none was measured
# for any company. Their code still runs above for the record; the values are not published and not counted.
NOT_YET_SCORED = {"H.2", "H.3", "H.5", "U.3", "U.4"}


def score_m_dimension(sec_m, epa_data, glassdoor_data, industry, subsignals=None, ticker=None, company_name=None, ftc=None, eeoc=None, fda=None, pay_ratio=None, insider=None):
    scores = {}
    sources_used = []
    ss = subsignals or {}

    # M.1 Pricing Ethics — CFPB if available
    cfpb_m1 = ss.get("cfpb", {}).get("M.1")
    if cfpb_m1 is not None:
        scores["M.1"] = cfpb_m1
        sources_used.append("CFPB")
    else:
        scores["M.1"] = 50  # No data = neutral, not generous

    # M.2 Data Ethics — HIBP breach data
    hibp_m2 = _hibp_m2(ss.get("hibp"), ticker)   # HIBP breaches only lower M.2 2026-12-09
    if hibp_m2 is not None:
        scores["M.2"] = hibp_m2
        sources_used.append("HIBP")
    else:
        scores["M.2"] = 50  # No breach data ≠ good data ethics

    # v1.2x Layered: fold FTC.M.2 blend into M.2
    if ftc is not None and isinstance(ftc, dict) and ftc.get("M.2") is not None:
        scores["M.2"] = round(scores["M.2"] * 0.9 + ftc["M.2"] * 0.1, 1)
        if "FTC" not in sources_used: sources_used.append("FTC")

    # M.3 Market Ethics — SEC + EPA legal penalties (downward signal) blended with
    # Fair Trade certification (positive supply-chain evidence). Fair Trade is the
    # strongest positive M.3 signal available — certifies fair compensation, safe
    # working conditions, and traceability.
    litigation = sec_m.get("litigation", {}).get("value")
    epa_penalties = epa_data.get("m_signals", {}).get("total_penalties", 0) if epa_data else 0
    epa_actions = epa_data.get("m_signals", {}).get("formal_actions", 0) if epa_data else 0
    total_legal = (litigation or 0) + epa_penalties

    # Legal-penalty-based score (downward)
    # v1.11.0: `else: legal_m3 = 85` used to fire for every company, because the SEC
    # litigation field is populated for none of them and EPA penalties for none either.
    # A company with no legal record found is not a company with no legal problems.
    if total_legal > 1000000000: legal_m3 = 20
    elif total_legal > 100000000: legal_m3 = 40
    elif total_legal > 10000000: legal_m3 = 55
    elif total_legal > 1000000: legal_m3 = 65
    elif total_legal > 0: legal_m3 = 75
    else:
        # No score. A zero here cannot be distinguished from an absence: the SEC
        # collector writes litigation {"value": 0} for all 1,048 records, JPMorgan
        # included, and the EPA records carry empty m_signals. There is no company for
        # which a 0 means 'we checked and found none'. Revisit this test if the
        # collector is ever fixed to report real figures — then a genuine 0 earns 85.
        legal_m3 = None

    # Fair Trade positive signal + USDA Organic (federal third-party supply-chain verification)
    ft_record = _get_fairtrade_record(ticker, company_name)
    ft_m3 = _score_from_fairtrade(ft_record)
    usda_record = _get_usda_organic_record(ticker, company_name)
    usda_m3 = _score_from_usda_organic(usda_record)
    
    # Gather positive certifications
    positive_signals = [s for s in (ft_m3, usda_m3) if s is not None]

    if positive_signals:
        # Average positive certification evidence, then blend with legal-penalty baseline.
        # Weight positive signals at 60%, legal at 40% — legal penalties can still drag
        # down a company with cert partials ($100M+ penalties matters even with Fair Trade coffee).
        cert_avg = sum(positive_signals) / len(positive_signals)
        # Blend with the legal baseline only when there IS one.
        scores["M.3"] = (round(cert_avg * 0.6 + legal_m3 * 0.4, 1)
                         if legal_m3 is not None else round(cert_avg, 1))
        if ft_m3 is not None and "Fair Trade" not in sources_used: sources_used.append("Fair Trade")
        if usda_m3 is not None and "USDA Organic" not in sources_used: sources_used.append("USDA Organic")
    elif legal_m3 is not None:
        scores["M.3"] = legal_m3
    else:
        # Neutral, and explicitly not evidence. It keeps its weight in D_M so the
        # dimension stays comparable; it stops counting toward coverage.
        scores["M.3"] = 50
        ABSENCE_DERIVED.add("M.3")

    if litigation: sources_used.append("SEC")
    if epa_penalties > 0 or epa_actions > 0: sources_used.append("EPA")

    # 2026-11-28: EEOC no longer adjusts M.3. #97 moved the settlement penalty to U.3, which it
    # describes; subtracting it here as well counted one settlement in two dimensions.

    # v1.2x Layered: fold pay_ratio.M.3_adj into M.3
    if pay_ratio is not None and isinstance(pay_ratio, dict):
        pr_adj = pay_ratio.get("M.3_adj", 0)
        if pr_adj != 0:
            scores["M.3"] = clamp(scores["M.3"] + pr_adj)
        if pay_ratio.get("ratio") and "SEC DEF 14A" not in sources_used:
            sources_used.append("SEC DEF 14A")

    # v1.2x Layered: fold insider.M.3_adj into M.3
    if insider is not None and isinstance(insider, dict):
        ins_adj = insider.get("M.3_adj", 0)
        if ins_adj != 0:
            scores["M.3"] = clamp(scores["M.3"] + ins_adj)
            if "SEC Form 4" not in sources_used: sources_used.append("SEC Form 4")

    # M.4 Product Ethics — CPSC recalls if available, else Glassdoor
    cpsc_m4 = ss.get("cpsc", {}).get("M.4")
    if cpsc_m4 is not None:
        scores["M.4"] = cpsc_m4
        sources_used.append("CPSC")
    else:
        gd_m = glassdoor_data.get("m_signals", {}) if glassdoor_data else {}
        if gd_m.get("mgmt_score") is not None:
            scores["M.4"] = round(gd_m["mgmt_score"] * 0.6 + gd_m.get("comp_score", 50) * 0.4, 1)
            sources_used.append("Glassdoor")
        else:
            scores["M.4"] = 50  # No data = neutral

    # v1.2x Layered: fold FDA blend into M.4
    if fda is not None and isinstance(fda, dict):
        # Reached only via ext["fda"], and fda is ABSENT from the stale aggregate entirely,
        # so this has never fired: zero of 1,045 rows cite FDA. CORRECTION to PR #74 and
        # #75, which blamed a key-name mismatch and called this "10 companies of real M.3
        # evidence". Both wrong: the key matches, the blend writes M.4 at 10% weight, and
        # the figure below is the one that matters.
        #
        # data/extended/ is CURRENT and holds an FDA score for 1431 tickers.
        # 381 have real recall counts and grade sensibly. But
        # 1050 have recalls=0 and score 85 — the project's signature constant,
        # applied to AAL, AA, ACN, ABNB, ACGL, ACM and a thousand others the FDA does not
        # regulate. "No recalls found" is not evidence of safety for a company the agency
        # has no jurisdiction over.
        #
        # Required order:
        #   1. make recalls == 0 contribute NOTHING (not 85), so an out-of-scope company
        #      cannot read as a clean record. ABSENCE_DERIVED is the mechanism.
        #   2. only then rebuild the aggregate so fda reaches this line.
        # Doing (2) first lifts M.4 for 1050 companies on no evidence.
        fda_score = fda.get("score")
        if fda_score is not None:
            scores["M.4"] = round(scores["M.4"] * 0.9 + fda_score * 0.1, 1)
            if "FDA" not in sources_used: sources_used.append("FDA")

    # M.5 Stakeholder Governance — B Corp legal structure is strongest (stakeholder-centric
    # fiduciary duty). 1% for the Planet is secondary (revenue-bound environmental pledge
    # signals structural stakeholder alignment). Both average if present. Fall back to FEC,
    # then Glassdoor CEO score.
    bcorp_m5 = None
    bcorp_record_m5 = _get_bcorp_record(ticker, company_name)
    if bcorp_record_m5 and bcorp_record_m5.get("bcorp_certified"):
        bcorp_m5 = _score_from_bcorp(bcorp_record_m5)
    
    op_record_m5 = _get_one_percent_record(ticker, company_name)
    op_m5 = _score_from_one_percent(op_record_m5)
    
    stakeholder_signals = [s for s in (bcorp_m5, op_m5) if s is not None]
    # FEC withheld 2026-12-22 (decided by Aaron). The committee lookup returned $0 for Walmart, Netflix, PepsiCo and 13
    # others and each scored as if it had spent nothing, and the ladder is raw dollars, which tracks company size. The
    # records are kept and not read until M.5 is rebuilt on FEC's own committee files.
    fec_m5 = None
    
    if stakeholder_signals:
        # Average certification evidence for stakeholder governance
        scores["M.5"] = round(sum(stakeholder_signals) / len(stakeholder_signals), 1)
        if bcorp_m5 is not None and "B Corp" not in sources_used: sources_used.append("B Corp")
        if op_m5 is not None and "1% for the Planet" not in sources_used: sources_used.append("1% for the Planet")
    elif fec_m5 is not None:
        scores["M.5"] = fec_m5
        sources_used.append("FEC")
    else:
        gd_m = glassdoor_data.get("m_signals", {}) if glassdoor_data else {}
        if gd_m.get("ceo_score") is not None:
            scores["M.5"] = gd_m["ceo_score"]
        else:
            scores["M.5"] = 50  # No data = neutral
            ABSENCE_DERIVED.add("M.5")

    # v1.2v UNIFORM: All 5 active sub-signals weighted equally at 0.20.
    # Was 0.20/0.20/0.20/0.25/0.15. Adjustments (FTC, EEOC, FDA, pay ratio,
    # insider, AHI penalty, HD penalty) apply downstream.
    # M.3 taxes paid 2026-12-26: replaces Market Ethics, whose inputs were all withheld. Measured both ways.
    _tx = _taxes_paid(ticker)
    if _tx is not None:
        scores["M.3"] = round(float(_tx["m3"]), 1)
        MEASURED_BY_SOURCE.add("M.3")
        ABSENCE_DERIVED.discard("M.3")
        if "SEC" not in sources_used:
            sources_used.append("SEC")
    else:
        scores["M.3"] = 50
        ABSENCE_DERIVED.add("M.3")

    D_M = 0.20*scores["M.1"] + 0.20*scores["M.2"] + 0.20*scores["M.3"] + 0.20*scores["M.4"] + 0.20*scores["M.5"]
    return round_score(D_M), scores, list(set(sources_used))


# A.1 from EPA GHGRP 2026-12-11 (DECISION-a1-is-epa-ghgrp-2023-and-only-lowers-like-m2.md). ghgrp_a1.py writes
# data/gov/ghgrp_a1.json. GHGRP sees only large US facilities, so its intensity is a lower bound on a company's real
# one: it can only lower A.1. Only a "measured" record (above its reference, so below 50) is used. A missing file
# leaves A.1 unmeasured; a corrupt file raises, so a broken collector is never published as "no emissions".
# EPA years 2026-12-16 (decided by Aaron): a new EPA reporting year waits for review. ghgrp_a1.py and tri_a3.py build
# only these years, and A.1 / A.3 use a file only if it is this year. To approve a reviewed year, change it here.
EPA_APPROVED_YEARS = {"GHGRP": 2023, "TRI": 2025}
_GHGRP_A1 = None


def _ghgrp_a1(ticker):
    """(A.1, source label) for a company GHGRP shows above its reference, else None."""
    global _GHGRP_A1
    if _GHGRP_A1 is None:
        _p = Path(__file__).resolve().parent / "data" / "gov" / "ghgrp_a1.json"
        if _p.exists():
            with open(_p) as _f:
                _d = json.load(_f)
            _GHGRP_A1 = (_d.get("companies") or {}, (_d.get("meta") or {}).get("data_year"))
        else:
            _GHGRP_A1 = ({}, None)
    cos, year = _GHGRP_A1
    if year != EPA_APPROVED_YEARS.get("GHGRP"):   # EPA years 2026-12-16: unreviewed year, not used
        return None
    r = cos.get(str(ticker or "").upper())
    if not isinstance(r, dict) or r.get("status") != "measured" or not isinstance(r.get("a1"), (int, float)) \
            or not 0 < r["a1"] < 50:
        return None
    return round(float(r["a1"]), 1), f"EPA GHGRP {year}"


# A.3 from EPA TRI 2026-12-11 (DECISION-a3-is-toxic-releases-from-tri-by-its-own-parent-field-only-lowering.md).
# tri_a3.py writes data/gov/tri_a3.json. TRI sees only reporting US facilities, so a company's on-site releases per
# $ revenue are a lower bound: it can only lower A.3. Only a "measured" record (above its reference, so below 50) is
# used. A missing file leaves A.3 unmeasured; a corrupt file raises.
_TRI_A3 = None


def _tri_a3(ticker):
    """(A.3, source label) for a company TRI shows above its reference, else None."""
    global _TRI_A3
    if _TRI_A3 is None:
        _p = Path(__file__).resolve().parent / "data" / "gov" / "tri_a3.json"
        if _p.exists():
            with open(_p) as _f:
                _d = json.load(_f)
            _TRI_A3 = (_d.get("companies") or {}, (_d.get("meta") or {}).get("data_year"))
        else:
            _TRI_A3 = ({}, None)
    cos, year = _TRI_A3
    if year != EPA_APPROVED_YEARS.get("TRI"):   # EPA years 2026-12-16: unreviewed year, not used
        return None
    r = cos.get(str(ticker or "").upper())
    if not isinstance(r, dict) or r.get("status") != "measured" or not isinstance(r.get("a3"), (int, float)) \
            or not 0 < r["a3"] < 50:
        return None
    return round(float(r["a3"]), 1), f"EPA TRI {year}"


def score_a_dimension(sec_a, epa_data, cdp_data, industry, subsignals=None, ticker=None, company_name=None, sbti=None):
    scores = {}
    sources_used = []
    ss = subsignals or {}
    cdp_a = cdp_data.get("a_signals", {}) if cdp_data else {}
    # CDP withheld 2026-12-02 (decided by Aaron). data/cdp/all_companies.json is a hand transcription of the 2024
    # cycle, frozen since April, with no per-record link, and it contradicts itself (Chevron F yet
    # "responder"). Until a maintained CDP source replaces it, its signals are not read.
    cdp_a = {}

    # A.1 Energy & Emissions — CDP climate (strongest), then certification-grounded
    # signals (Climate Neutral = measured + offset emissions; 1% for the Planet = revenue
    # pledge to environmental causes), then industry default.
    cn_record = _get_climate_neutral_record(ticker, company_name)
    cn_a1 = _score_from_climate_neutral(cn_record)
    op_record = _get_one_percent_record(ticker, company_name)
    op_a1 = _score_from_one_percent(op_record)
    env_signals = [s for s in (cn_a1, op_a1) if s is not None]
    
    if cdp_a.get("cdp_climate_score") is not None:
        # CDP is authoritative — use it, optionally blend with cert signals if present
        cdp_score = cdp_a["cdp_climate_score"]
        if env_signals:
            # Weight CDP at 70%, certs at 30% (CDP is more specific to emissions; certs are
            # positive commitments but don't guarantee actual reduction achievement)
            scores["A.1"] = round(cdp_score * 0.7 + (sum(env_signals) / len(env_signals)) * 0.3, 1)
            if cn_a1 is not None and "Climate Neutral" not in sources_used: sources_used.append("Climate Neutral")
            if op_a1 is not None and "1% for the Planet" not in sources_used: sources_used.append("1% for the Planet")
        else:
            scores["A.1"] = cdp_score
        sources_used.append("CDP")
    elif env_signals:
        # No CDP data but certifications present — use their average
        scores["A.1"] = round(sum(env_signals) / len(env_signals), 1)
        if cn_a1 is not None and "Climate Neutral" not in sources_used: sources_used.append("Climate Neutral")
        if op_a1 is not None and "1% for the Planet" not in sources_used: sources_used.append("1% for the Planet")
    else:
        defaults = {"energy": 30, "manufacturing": 45, "tech": 50, "finance": 65,
                    "healthcare": 55, "retail": 50, "food": 55, "media": 60,
                    "telecom": 45, "defense": 40, "auto": 40, "default": 50}
        scores["A.1"] = defaults.get(industry, 50)
        INDUSTRY_DERIVED.add("A.1")
        if "Industry" not in sources_used: sources_used.append("Industry")

    # v1.2x Layered: fold SBTi.A.1_adj into A.1
    if sbti is not None and isinstance(sbti, dict):
        a1_adj = sbti.get("A.1_adj", 0)
        if a1_adj != 0:
            # SBTi adjusts a neutral base, not an industry table: completes #115 (2026-12-02). Before, energy 30 plus an
            # SBTi adjustment was published as measured (CVX A.1 0).
            if "A.1" in INDUSTRY_DERIVED:
                scores["A.1"] = 50
            scores["A.1"] = clamp(scores["A.1"] + a1_adj)
            if "SBTi" not in sources_used: sources_used.append("SBTi")
            INDUSTRY_DERIVED.discard("A.1")

    # A.2 Water — CDP water
    if cdp_a.get("cdp_water_score") is not None:
        scores["A.2"] = cdp_a["cdp_water_score"]
        if "CDP" not in sources_used: sources_used.append("CDP")
    else:
        scores["A.2"] = 50

    # A.3 Land & Habitat — USDA Organic is strongest signal (soil health + no synthetic chemicals
    # is literally the A.3 definition), then industry+EPA sub-signal, then EPA violations.
    usda_record = _get_usda_organic_record(ticker, company_name)
    usda_a3 = _score_from_usda_organic(usda_record)
    land_score = ss.get("land", {}).get("A.3")
    
    if usda_a3 is not None:
        # If we also have the industry/EPA sub-signal, blend for a more nuanced score
        if land_score is not None:
            scores["A.3"] = round(usda_a3 * 0.7 + land_score * 0.3, 1)
            sources_used.append("USDA Organic")
            if "Industry" not in sources_used: sources_used.append("Industry")
        else:
            scores["A.3"] = usda_a3
            sources_used.append("USDA Organic")
    elif land_score is not None:
        scores["A.3"] = land_score
        sources_used.append("Industry")
        # v1.16.0: this branch is the DEFORESTATION_RISK industry table and nothing else.
        # It reaches 235 companies with a non-neutral value, keyed on SIC: every software
        # and semiconductor company scores 65.0, every health insurer and bank 70.0. The
        # "Industry" source above said so all along; A.3 was simply never in the derived
        # set, so real_count credited all 235 as evidence about the company.
        # No discard needed — A.3's branches are if/elif, so exactly one runs. U.4 and A.1
        # need add-then-discard because theirs are not exclusive.
        # The blend branch above stays credited: 70% of its value is a USDA Organic
        # certification, and A.1's precedent is to withdraw the mark when real data arrives.
        # Measured: 68 published labels move, 13 of them from Limited to None — companies
        # whose ONLY credited sub-signal was this table.
        # See claude/MEASUREMENT-a3-is-235-not-248-and-the-epa-ladder-is-dead.md
        INDUSTRY_DERIVED.add("A.3")
    else:
        epa_a = epa_data.get("a_signals", {}) if epa_data else {}
        if epa_a.get("total_violations_3yr") is not None:
            v = epa_a["total_violations_3yr"]
            if v == 0: scores["A.3"] = 85
            elif v <= 3: scores["A.3"] = 65
            elif v <= 10: scores["A.3"] = 45
            elif v <= 20: scores["A.3"] = 30
            else: scores["A.3"] = 15
            sources_used.append("EPA")
        else:
            scores["A.3"] = 50

    # A.4 Product Lifecycle — iFixit hardware scores (strongest), then certification-grounded
    # signals (B Corp Environment + Fair Trade + USDA Organic + Climate Neutral), then CDP forests, then default.
    hw_score = ss.get("hardware", {}).get("A.4")
    # Industry-table A.4 from subsignal_pipelines is no score: completes #115 (2026-12-02). score_hardware returns
    # HARDWARE_INDUSTRY_DEFAULTS[industry] with source "Industry" when iFixit has none; taken here it
    # went unmarked and pre-empted certifications and CDP Forests. Fall through to the measured paths.
    if hw_score is not None and ((ss or {}).get("hardware") or {}).get("source") == "Industry":
        hw_score = None
    # iFixit typed tables withheld 2026-12-02: IFIXIT_SCORES is a dict typed into subsignal_pipelines.py. A.4 falls
    # through to certifications, then the withheld table.
    hw_score = None
    if hw_score is not None:
        scores["A.4"] = hw_score
        hw_src = ss.get("hardware", {}).get("source", "iFixit")
        if hw_src not in sources_used: sources_used.append(hw_src)
    else:
        # Certification signals: B Corp Environment + Fair Trade traceability + USDA Organic + Climate Neutral
        bcorp_record = _get_bcorp_record(ticker, company_name)
        bcorp_a4 = _score_from_bcorp(bcorp_record)
        ft_record = _get_fairtrade_record(ticker, company_name)
        ft_a4 = _score_from_fairtrade(ft_record)
        usda_record_a4 = _get_usda_organic_record(ticker, company_name)
        usda_a4 = _score_from_usda_organic(usda_record_a4)
        cn_record_a4 = _get_climate_neutral_record(ticker, company_name)
        cn_a4 = _score_from_climate_neutral(cn_record_a4)
        cert_signals = [s for s in (bcorp_a4, ft_a4, usda_a4, cn_a4) if s is not None]
        
        if cert_signals:
            scores["A.4"] = round(sum(cert_signals) / len(cert_signals), 1)
            if bcorp_a4 is not None and "B Corp" not in sources_used: sources_used.append("B Corp")
            if ft_a4 is not None and "Fair Trade" not in sources_used: sources_used.append("Fair Trade")
            if usda_a4 is not None and "USDA Organic" not in sources_used: sources_used.append("USDA Organic")
            if cn_a4 is not None and "Climate Neutral" not in sources_used: sources_used.append("Climate Neutral")
        elif cdp_a.get("cdp_forests_score") is not None:
            scores["A.4"] = cdp_a["cdp_forests_score"]
        else:
            hw_defaults = {"tech": 40, "telecom": 45, "manufacturing": 50, "default": 55}
            scores["A.4"] = hw_defaults.get(industry, 55)
            INDUSTRY_DERIVED.add("A.4")
            if "Industry" not in sources_used: sources_used.append("Industry")

    # v1.2v UNIFORM: All 4 active sub-signals weighted equally at 0.25.
    # Was 0.30/0.25/0.20/0.25. SBTi bonus applies downstream.
    # A is a 4-signal dimension in v1.2.0 — no A.5 in canonical spec.
    # industry tables withheld 2026-12-01 (decided by Aaron, as #113 did for H.2). These values came from
    # per-industry lookup tables, not from the company, and caused 33 of the 34 A floor caps.
    # A value from a measured path is never marked INDUSTRY_DERIVED and is kept.
    # A.1 from EPA GHGRP, only lowers 2026-12-11: after every other A.1 path, before the reset below.
    _g = _ghgrp_a1(ticker)
    if _g is not None:
        scores["A.1"] = _g[0]
        INDUSTRY_DERIVED.discard("A.1")
        ABSENCE_DERIVED.discard("A.1")
        if _g[1] not in sources_used:
            sources_used.append(_g[1])
    # A.3 from EPA TRI, only lowers 2026-12-11: after every other A.3 path, before the reset below.
    _t3 = _tri_a3(ticker)
    if _t3 is not None:
        scores["A.3"] = _t3[0]
        INDUSTRY_DERIVED.discard("A.3")
        ABSENCE_DERIVED.discard("A.3")
        if _t3[1] not in sources_used:
            sources_used.append(_t3[1])
    for _k in ['A.1', 'A.3', 'A.4']:
        if _k in INDUSTRY_DERIVED:
            scores[_k] = 50
            INDUSTRY_DERIVED.discard(_k)
            ABSENCE_DERIVED.add(_k)
    D_A = 0.25*scores["A.1"] + 0.25*scores["A.2"] + 0.25*scores["A.3"] + 0.25*scores["A.4"]
    return round_score(D_A), scores, list(set(sources_used))


# N.5 filing discipline 2026-12-22. sec_filing_n5.py writes data/gov/sec_filing_n5.json: every late report and restatement
# of the last three years with its accession number, and N.5 = max(10, 50 - 10 x late reports - 20 x restatements).
_SEC_FILING_N5 = None


def _sec_filing_n5(ticker):
    """(N.5, source label) for a company with a late report or a restatement in the last three years, else None."""
    global _SEC_FILING_N5
    if _SEC_FILING_N5 is None:
        _p = Path(__file__).resolve().parent / "data" / "gov" / "sec_filing_n5.json"
        if _p.exists():
            with open(_p) as _f:
                _SEC_FILING_N5 = json.load(_f).get("companies") or {}
        else:
            _SEC_FILING_N5 = {}
    r = _SEC_FILING_N5.get(str(ticker or "").upper())
    if not isinstance(r, dict) or r.get("status") != "measured" or not isinstance(r.get("n5"), (int, float)) \
            or not 0 < r["n5"] < 50:
        return None
    return round(float(r["n5"]), 1), "SEC"


# N.3 worker disclosure 2026-12-26 (decided by Aaron). worker_facts_n3.py writes data/gov/worker_facts.json: which of ten facts
# about its workers each company gives in its 10-K, with the sentence that gives it, and N.3 = min(80, 34 + 8 x facts).
_WORKER_FACTS = None


def _worker_facts(ticker):
    """The worker disclosure record of a company whose report was read, else None."""
    global _WORKER_FACTS
    if _WORKER_FACTS is None:
        _p = Path(__file__).resolve().parent / "data" / "gov" / "worker_facts.json"
        try:
            with open(_p) as _f:
                _WORKER_FACTS = json.load(_f).get("companies") or {}
        except (OSError, ValueError):
            _WORKER_FACTS = {}
    r = _WORKER_FACTS.get(str(ticker or "").upper())
    if not isinstance(r, dict) or not r.get("measured") or not isinstance(r.get("n3"), (int, float)) or not 0 < r["n3"] < 100:
        return None
    return r


def score_n_dimension(sec_n, cdp_data, epa_data, industry, gri=None, ticker=None):
    scores = {}
    sources_used = []
    # v1.0.2 removed N.1 (Narrative Integrity), N.3 (Stakeholder Engagement), N.4 (Narrative Courage).
    # Only N.2 (Reporting Quality via CDP) and N.5 (Filing Discipline via SEC) remain.

    cdp_n = cdp_data.get("n_signals", {}) if cdp_data else {}
    # CDP withheld 2026-12-02 (decided by Aaron). data/cdp/all_companies.json is a hand transcription of the 2024
    # cycle, frozen since April, with no per-record link, and it contradicts itself (Chevron F yet
    # "responder"). Until a maintained CDP source replaces it, its signals are not read.
    cdp_n = {}
    if cdp_n.get("cdp_non_responder") is True:
        # Only penalize large companies — small companies may not have resources for CDP
        scores["N.2"] = 30  # Mild penalty, not 5
        sources_used.append("CDP")
    elif cdp_n.get("disclosure_quality"):
        q = cdp_n["disclosure_quality"]
        if "EXCELLENT" in q: scores["N.2"] = 90
        elif "GOOD" in q: scores["N.2"] = 70
        elif "PARTIAL" in q: scores["N.2"] = 45
        else: scores["N.2"] = 25
        sources_used.append("CDP")
    else:
        scores["N.2"] = 50

    # v1.2x Layered: fold GRI.N.2_adj into N.2
    if gri is not None and isinstance(gri, dict):
        n2_adj = gri.get("N.2_adj", 0)
        if n2_adj != 0:
            scores["N.2"] = clamp(scores["N.2"] + n2_adj)
            if "GRI" not in sources_used: sources_used.append("GRI")

    # v1.11.0 withdrew the old N.5 "Filing Volume": it scored 90 for 1,041 of 1,139 companies, because filing mandatory
    # reports is the entry condition for this dataset, not a transparency choice.
    # N.5 filing discipline 2026-12-22 (decided by Aaron): late reports and restatements from SEC's own filing lists.
    # It only lowers. A company with neither is a clean 50, ABSENCE_DERIVED: a clean record is the norm (about 97%).
    _n5 = _sec_filing_n5(ticker)
    if _n5 is not None:
        scores["N.5"] = _n5[0]
        if _n5[1] not in sources_used:
            sources_used.append(_n5[1])
    else:
        scores["N.5"] = 50
        ABSENCE_DERIVED.add("N.5")

    # N.3 worker disclosure 2026-12-26: measured both ways. Two facts is the typical company and scores 50 (MEASURED_BY_SOURCE).
    _wf = _worker_facts(ticker)
    if _wf is not None:
        scores["N.3"] = round(float(_wf["n3"]), 1)
        MEASURED_BY_SOURCE.add("N.3")
        if "SEC" not in sources_used:
            sources_used.append("SEC")
    else:
        scores["N.3"] = 50
        ABSENCE_DERIVED.add("N.3")

    # Three sub-signals at equal weight. N.2 is a neutral 50 for every company until a maintained source replaces CDP. The
    # published D_N is the mean of the measured ones (compute in score_company, v1.17.0). N.1 and N.4 are defined and not scored.
    D_N = (scores["N.2"] + scores["N.3"] + scores["N.5"]) / 3
    return round_score(D_N), scores, sources_used


def round_score(val):
    """Round down unless decimal is .6 or higher."""
    import math
    remainder = round(val - math.floor(val), 4)  # Avoid float precision issues
    return int(math.ceil(val)) if remainder >= 0.6 else int(math.floor(val))


def _pub_sources(src):
    """A published source list: sorted, unique, without "Industry..." labels (not evidence). one measured rule 2026-12-10"""
    return sorted({str(x) for x in (src or []) if not str(x).startswith("Industry")})


def _compute_confidence(real_count, total=20):
    """v1.15.0: four plain labels, banded on the ABSOLUTE count of sub-signals with real
    data about this company.

        0        None       no sub-signal has real data
        1-3      Limited
        4-9      Partial
        10+      Strong

    WHY THE BANDS CHANGED, measured 2026-10-29 over 1,045 scored companies

    v1.2.1 banded on percentage-of-total, with thresholds chosen for a system expected to
    reach 12-15 of 18. The median company has 2. The result was that "Estimated" described
    856 companies — 82% of the index — and therefore described nothing, while "Verified"
    described one company and claimed something this index cannot support.

    The Limited/Estimated boundary also sat at 0.21, which is 3.8 of 18: it separated a
    company with four real sub-signals from one with three, in the exact spot where most of
    the index sits. Marking A.3 as industry-derived moved 66 labels across that line for no
    evidentiary reason, which is how the band itself came under examination.

    New distribution: None 334 · Limited 578 · Partial 99 · Strong 34.

    "Strong" keeps its meaning: it required 12+ of 18 and covered 29 companies; at 10+ it
    covers 34. "Verified" is retired because nothing here is verified. "Estimated" is
    retired because it implied an estimate had been made for the 334 companies that have no
    data at all.

    `total` is kept in the signature because callers pass it and `signal_coverage` still
    quotes it, but it no longer affects the label: a count of real sub-signals means the
    same thing whether the denominator is 18 or 19. That decoupling is deliberate — the
    denominator has changed twice in this project's history and silently moved every label
    both times.
    """
    n = real_count or 0
    if n >= 10: return "Strong"
    if n >= 4: return "Partial"
    if n >= 1: return "Limited"
    return "None"


def compute_composite(D_H, D_U, D_M, D_A, D_N, measured="HUMAN"):
    """v1.17.0 (decided by Aaron 2026-12-22): the average of the measured dimensions and one neutral 50.

    A dimension with no measured sub-signal is left out instead of counting as 50. The one neutral 50 holds back a score
    that rests on little: one measured dimension counts half, two count two thirds, five count five sixths.
    `measured` names the dimensions with data. MEASUREMENT-the-composite-from-measured-dimensions-and-one-neutral-50.md

    FLOOR RULE: if ANY dimension < 42, composite is capped at 50.
    Severe failure in any single HUMAN dimension means the company cannot earn a
    composite above 50, even if the other four dimensions average it higher. This
    protects users from companies with one severely failing dimension (e.g.,
    harm_documentation penalties zeroing out M for J&J / Bayer / Purdue-style cases).

    Returns 4-tuple (signature preserved for backward compatibility):
      (composite, floor_triggered, balance_floor_unused, triggering_dimension)

    The 3rd element (balance_floor_unused) is always False — the legacy multi-tier
    "balance floor" rule was removed in v1.1.0; the placeholder is retained so the
    api_server caller can serialize a stable schema without churn. Schedule for
    full removal in v1.3 once iOS / extension consumers are audited.

    floor_triggered fires whenever min_dim < 42, even if the mean was already ≤ 50
    (signals "severe single-dim failure" to UI consumers regardless of cap effect).
    """
    dims = {k: v for k, v in {"H": D_H, "U": D_U, "M": D_M, "A": D_A, "N": D_N}.items() if k in measured}
    if not dims:
        return 50, False, False, None
    composite = (sum(dims.values()) + 50) / (len(dims) + 1)
    min_dim_value = min(dims.values())

    if min_dim_value < 42:
        composite = min(composite, 50)
        triggering_dimension = min(dims, key=dims.get)
        return round_score(composite), True, False, triggering_dimension

    return round_score(composite), False, False, None

def get_hi_grade(composite, verified=False):
    """Score-only system. All companies return 'scored'. Gold HI Grade is checked separately."""
    return "scored", ""


# ═══════════════════════════════════════════════════════════════════════
# GOLD HI GRADE GATE — v1.2.0 (gate logic unchanged from v1.1.0)
# ═══════════════════════════════════════════════════════════════════════
# Single rule: All 5 HUMAN dimensions ≥ 60, each backed by ≥1 real data source,
# AND no active warning/critical decay alert.
#
# v1.0.x had: composite threshold + balance floor + integrity gate (3 gates with
# adaptive threshold, ratchet, etc.). v1.1.0 supersedes all of that.
#
# Why simplified: humanwashing and algorithmic harm are absorbed *into* dimension
# scores via sub-signal pipelines (M.2 catches data-ethics violations, U.4 catches
# manipulative empathy, etc.), so they no longer need a separate gate. Decay
# remains a separate gate because it captures real-time signals that backward-
# looking dimension data can't see fast enough (Oracle layoffs ≠ caught by
# annual SEC filings).

GOLD_DIM_THRESHOLD = 60   # Each HUMAN dimension must score ≥ 60
GOLD_DECAY_BLOCKING = {"warning", "critical"}  # decay levels that block Gold


def check_hi_certified(record, decay_data=None):
    """Check Gold HI Grade eligibility per v1.2.0 rule (gate logic unchanged from v1.1.0).
    
    Returns (is_gold, gates_dict) where gates_dict reports per-gate pass/fail
    for use in audit drill-downs.
    
    Gate 1 — DIMENSIONS: All 5 dims (H/U/M/A/N) ≥ GOLD_DIM_THRESHOLD (60)
    Gate 2 — EVIDENCE:   Each dim has ≥1 real data source (not Seed/default)
    Gate 3 — MOMENTUM:   decay_level not in GOLD_DECAY_BLOCKING (warning/critical)
    """
    dims = {
        "H": record.get("D_H", 0),
        "U": record.get("D_U", 0),
        "M": record.get("D_M", 0),
        "A": record.get("D_A", 0),
        "N": record.get("D_N", 0),
    }
    
    # Gate 1: every dim ≥ 60
    dim_pass = {k: v >= GOLD_DIM_THRESHOLD for k, v in dims.items()}
    gate_dimensions = all(dim_pass.values())
    
    # Gate 2: every dim has ≥1 real source
    # Real source = anything that's NOT just ["Seed Estimate"] or empty.
    # Manual Scoring (seed) records explicitly fail this gate — Gold requires
    # pipeline-verified evidence per the B2B "no black boxes" claim.
    genome = record.get("genome", {})
    evidence_pass = {}
    for dim_key in "HUMAN":
        sources = genome.get(dim_key, {}).get("sources", [])
        # Exclude Seed Estimate and require at least one real source
        real = [s for s in sources if s and s != "Seed Estimate"]
        evidence_pass[dim_key] = len(real) >= 1
    gate_evidence = all(evidence_pass.values())
    
    # Gate 3: decay momentum check
    decay_level = "stable"  # default if no decay data
    if decay_data:
        decay_level = decay_data.get("decay_level", "stable")
    elif record.get("decay_level"):
        decay_level = record.get("decay_level")
    gate_momentum = True  # decay and features withheld 2026-12-09: decay no longer gates the badge
    
    gates = {
        "dimensions": gate_dimensions,
        "evidence": gate_evidence,
        "momentum": gate_momentum,
        "_detail": {
            "dim_pass": dim_pass,
            "evidence_pass": evidence_pass,
            "decay_level": "withheld",
        }
    }
    
    return all([gate_dimensions, gate_evidence, gate_momentum]), gates


# Legacy threshold function — kept as no-op shim for any caller that hasn't
# migrated to check_hi_certified yet. v1.1.0 has no adaptive threshold;
# Gold is determined per-company by the 3-gate rule above.
def compute_gold_threshold(all_scores):
    """DEPRECATED in v1.1.0 (still deprecated in v1.2.0). Returns GOLD_DIM_THRESHOLD
    for backward compatibility. Old callers expecting a composite threshold should
    be migrated to check_hi_certified."""
    return GOLD_DIM_THRESHOLD



# ═══════════════════════════════════════════════════════════════════════
# ALGORITHMIC HARM INDEX — Cross-cutting penalty
# Measures whether a company's algorithms empower or exploit humans.
# Hits M, U, H, N — like humanwashing detection, but for algorithms.
# ═══════════════════════════════════════════════════════════════════════

# Curated from FTC actions, congressional testimony, academic research,
# platform transparency reports, and documented harm events.
# 5 factors (0-100, higher = more harmful):
#   division:       amplifies outrage, tribalism, polarization
#   addiction:       dopamine loops, infinite scroll, dark patterns
#   manipulation:    exploits vulnerable users (kids, mental health, financial stress)
#   transparency:    discloses how algorithms work (inverted: lower = less transparent)
#   human_override:  users can opt out or control the algorithm (inverted)

ALGO_HARM_DATA = {
    # Social media — highest harm
    "META":  {"division": 85, "addiction": 90, "manipulation": 80, "transparency": 25, "human_override": 30,
              "flags": ["Instagram teen mental health crisis", "Engagement algorithm amplifies outrage", "Algorithmic feed replaced chronological", "Whistleblower confirmed harm awareness"]},
    "SNAP":  {"division": 40, "addiction": 75, "manipulation": 70, "transparency": 30, "human_override": 35,
              "flags": ["Streaks create artificial social pressure", "Discover feed optimizes engagement over wellbeing"]},
    # Video platforms
    "GOOG":  {"division": 70, "addiction": 75, "manipulation": 55, "transparency": 40, "human_override": 45,
              "flags": ["YouTube autoplay radicalization pipeline", "Kids content algorithm failures", "Search ranking manipulation for ad revenue"]},
    "GOOGL": {"division": 70, "addiction": 75, "manipulation": 55, "transparency": 40, "human_override": 45,
              "flags": ["YouTube autoplay radicalization pipeline", "Kids content algorithm failures"]},
    "NFLX":  {"division": 15, "addiction": 60, "manipulation": 30, "transparency": 35, "human_override": 50,
              "flags": ["Autoplay next episode", "Algorithmic thumbnails personalized to maximize clicks"]},
    # E-commerce / marketplace
    "AMZN":  {"division": 15, "addiction": 45, "manipulation": 55, "transparency": 20, "human_override": 30,
              "flags": ["Dynamic pricing algorithms", "Dark patterns in Prime cancellation", "Buy Box manipulation"]},
    "BKNG":  {"division": 10, "addiction": 40, "manipulation": 60, "transparency": 25, "human_override": 30,
              "flags": ["Fake urgency dark patterns", "Hidden fees revealed late", "Pressure-based conversion"]},
    # Ride-hailing / gig economy
    "UBER":  {"division": 10, "addiction": 30, "manipulation": 55, "transparency": 25, "human_override": 20,
              "flags": ["Surge pricing exploits demand spikes", "Driver gamification manipulation", "Algorithmic wage suppression"]},
    "LYFT":  {"division": 10, "addiction": 25, "manipulation": 45, "transparency": 30, "human_override": 25,
              "flags": ["Surge pricing", "Driver earnings opacity"]},
    # Social / messaging
    "PINS":  {"division": 20, "addiction": 55, "manipulation": 35, "transparency": 40, "human_override": 50,
              "flags": ["Infinite scroll feed", "Body image content concerns"]},
    "RDDT":  {"division": 55, "addiction": 50, "manipulation": 30, "transparency": 50, "human_override": 60,
              "flags": ["Recommendation algo can push extreme communities", "Strong community moderation helps"]},
    # Tech platforms
    "AAPL":  {"division": 5, "addiction": 20, "manipulation": 15, "transparency": 45, "human_override": 70,
              "flags": ["Screen Time tools show commitment", "App Store ranking opacity"]},
    "MSFT":  {"division": 10, "addiction": 25, "manipulation": 20, "transparency": 50, "human_override": 60,
              "flags": ["LinkedIn feed engagement-driven", "Copilot dependency concerns"]},
    # Fintech / payments
    "PYPL":  {"division": 5, "addiction": 20, "manipulation": 35, "transparency": 30, "human_override": 40,
              "flags": ["BNPL algorithms target financially vulnerable"]},
    "SQ":    {"division": 5, "addiction": 30, "manipulation": 35, "transparency": 30, "human_override": 40,
              "flags": ["Cash App gambling-like features", "Algorithmic lending"]},
    "AFRM":  {"division": 5, "addiction": 25, "manipulation": 50, "transparency": 30, "human_override": 35,
              "flags": ["BNPL targets impulse purchases", "Algorithmic credit scoring"]},
    # Gaming
    "EA":    {"division": 15, "addiction": 70, "manipulation": 65, "transparency": 20, "human_override": 25,
              "flags": ["Loot box algorithms designed for addiction", "Pay-to-win mechanics", "Targets minors"]},
    "TTWO":  {"division": 15, "addiction": 60, "manipulation": 55, "transparency": 25, "human_override": 30,
              "flags": ["GTA Online shark cards", "NBA 2K microtransaction pressure"]},
    "ATVI":  {"division": 10, "addiction": 55, "manipulation": 45, "transparency": 30, "human_override": 35,
              "flags": ["Matchmaking patents designed to push purchases", "Engagement optimization"]},
    # Telecom
    "T":     {"division": 5, "addiction": 10, "manipulation": 30, "transparency": 25, "human_override": 35,
              "flags": ["Algorithmic throttling", "Opaque data pricing"]},
    "CMCSA": {"division": 10, "addiction": 15, "manipulation": 35, "transparency": 20, "human_override": 25,
              "flags": ["Data cap algorithms", "Bundle pricing dark patterns"]},
    # Retail — low harm
    "WMT":   {"division": 5, "addiction": 15, "manipulation": 20, "transparency": 40, "human_override": 60, "flags": []},
    "COST":  {"division": 0, "addiction": 5, "manipulation": 5, "transparency": 60, "human_override": 80, "flags": []},
    "TGT":   {"division": 5, "addiction": 15, "manipulation": 15, "transparency": 45, "human_override": 60, "flags": []},
    # ─── v1.2y-evidence-fixes: bottom-scorer AHI entries (public record) ───
    "BYTEDANCE": {"division": 80, "addiction": 95, "manipulation": 80, "transparency": 15, "human_override": 15,
                  "flags": ["For You algorithm optimized for session length (internal docs leak 2022)",
                            "Documented teen mental-health content promotion (WSJ investigation 2021)",
                            "Douyin (China) vs TikTok (West) show different content curation (Center for Humane Tech research 2022)",
                            "Opaque moderation escalation (Congressional testimony 2023)"]},
    "WISH":      {"division": 25, "addiction": 45, "manipulation": 85, "transparency": 10, "human_override": 15,
                  "flags": ["Dark patterns in pricing display (FTC consent order 2023)",
                            "Counterfeit product prevalence (Paris Commercial Court ruling 2020)",
                            "Misleading original-price strikethrough (class action 2022)",
                            "Opaque merchant moderation practices"]},
    "CVIEW":     {"division": 20, "addiction": 5, "manipulation": 75, "transparency": 5, "human_override": 5,
                  "flags": ["Non-consensual facial image scraping (3B+ images, ACLU v. Clearview settlement 2022)",
                            "Biometric database without subject consent (Illinois BIPA violations)",
                            "Sold to law enforcement without public oversight (NYT expose 2020)",
                            "Banned in Canada, UK, France, Italy, Australia (regulatory rulings 2021-2023)"]},
    "BABA":      {"division": 15, "addiction": 30, "manipulation": 60, "transparency": 20, "human_override": 25,
                  "flags": ["Algorithmic merchant ranking with paid placement opacity",
                            "Counterfeit goods platform moderation concerns (USTR Notorious Markets List)"]},
    # (end v1.2y-evidence-fixes additions)
}

def compute_algo_harm(ticker):
    """
    Compute Algorithmic Harm Index — cross-cutting penalty.
    Returns harm score + per-dimension penalties + flags.
    """
    data = ALGO_HARM_DATA.get(ticker.upper())
    if not data:
        return {"algo_harm_score": 0, "penalties": {"H": 0, "U": 0, "M": 0, "N": 0}, "flags": [], "has_harm": False}
    
    # Composite harm score: weighted average of 5 factors (matches spec v1.1)
    harm = (
        data["division"] * 0.25 +
        data["addiction"] * 0.25 +
        data["manipulation"] * 0.20 +
        (100 - data["transparency"]) * 0.15 +
        (100 - data["human_override"]) * 0.15
    )
    
    # Only apply penalties if harm > 30
    if harm <= 30:
        # v1.2y-ahi-components: even without penalty, expose components
        low_components = {
            "division": data["division"],
            "addiction": data["addiction"],
            "manipulation": data["manipulation"],
            "transparency": data["transparency"],
            "human_override": data["human_override"],
        }
        return {"algo_harm_score": round(harm, 1), "penalties": {"H": 0, "U": 0, "M": 0, "N": 0}, "flags": data.get("flags", []), "has_harm": False, "components": low_components}
    
    # Penalties scale: max -15 per dimension at harm=100
    pf = (harm - 30) / 70  # 0 to 1
    penalties = {
        "H": round(-pf * 10, 1),   # H.1 — algo replaces human editorial judgment
        "U": round(-pf * 15, 1),   # U.1 + U.4 — exploiting users isn't empathy
        "M": round(-pf * 15, 1),   # M.4 — dark patterns, addiction, manipulation
        "N": round(-pf * 10, 1),   # N.4 — claiming to "connect" while dividing
    }
    
    # v1.2y-ahi-components: expose the 5 factors that produce the AHI score for journalist/UI auditability
    components = {
        "division": data["division"],
        "addiction": data["addiction"],
        "manipulation": data["manipulation"],
        "transparency": data["transparency"],
        "human_override": data["human_override"],
    }
    return {"algo_harm_score": round(harm, 1), "penalties": penalties, "flags": data.get("flags", []), "has_harm": True, "components": components}


def score_company(company_name, ticker="", sec_data=None, epa_data=None,
                  cdp_data=None, job_data=None, glassdoor_data=None,
                  subsignal_data=None):
    # 2026-12-01: jobs file retired from scoring (decided by Aaron). data/jobs/all_companies.json is
    # 37 hand-scored rows last changed 2026-04-14; one adjusted_score fed H.1, H.5 again, HW.3 and the
    # source count. FINDING-the-jobs-source-is-a-37-row-file-from-april-and-its-hand-scores-count-twice.md
    # Glassdoor typed tables withheld 2026-12-02: glassdoor_pipeline.py is a 43-entry dict typed in March, no fetch.
    # The file still feeds the company list in main(); it no longer feeds any value.
    glassdoor_data = None
    job_data = None
    INDUSTRY_DERIVED.clear()
    ABSENCE_DERIVED.clear()
    MEASURED_BY_SOURCE.clear()
    sic = sec_data.get("n_signals", {}).get("sic", "") if sec_data else ""
    industry = get_industry(sic)
    
    # Load subsignal data if available
    ss = subsignal_data or {}
    if not ss and ticker:
        try:
            ss_file = Path("data/subsignals/all_subsignals.json")
            if ss_file.exists():
                all_ss = json.load(open(ss_file))
                ss = all_ss.get(ticker.upper(), {})
        except:
            pass

    sec_h = sec_data.get("h_signals", {}) if sec_data else {}
    sec_m = sec_data.get("m_signals", {}) if sec_data else {}
    sec_h = with_worker_count(ticker, sec_h, sec_m)       # the annual report's own count, part-time included
    sec_n = sec_data.get("n_signals", {}) if sec_data else {}
    sec_u = sec_data.get("u_signals", {}) if sec_data else {}

    # ═══ v1.2x LAYERED SCORING — Load ext BEFORE dimension calls ═══
    # Weak-source blends (OSHA, DOL, BBB, FTC, FDA, EEOC, USPTO, pay ratio,
    # insider, GRI, SBTi) are passed INTO their target sub-signal functions.
    # Cross-cutting modifiers (AHI, HD) remain applied AT DIMENSION LEVEL below.
    ext = {}
    if ticker:
        try:
            # ===== THE WEAK-SOURCE LAYER IS FED BY A STALE AGGREGATE. =====
            # Measured 2026-11-03. This file is the ONLY input to every blend below, and it
            # was last written 2026-10-19 — fifteen days before the per-ticker files in
            # data/extended/ that it is meant to aggregate. Its contents:
            #
            #   patents eeoc pay_ratio insider gri sbti charity   1431 present /  0 scored
            #   bbb                                                306 present / 27 scored
            #   ftc / osha / dol                                  ~300 present /  0 scored
            #   fda                                               ABSENT ENTIRELY
            #
            # So the whole v1.2x Layered layer delivers ONE source: BBB,
            # for 27 companies. Everything else is null in the file that
            # is actually read. The nightly writes data/extended/<TICKER>.json and never
            # rebuilds this.
            #
            # REBUILDING THIS FILE IS NOT HYGIENE. data/extended/ is current and holds an
            # FDA score for 1431 tickers, of which 1050 have recalls=0 and
            # score 85 — AAL, AA, ACN, ABNB, ACGL, ACM among them: airlines, aluminium,
            # consulting, home rentals, industries the FDA does not regulate. Regenerating
            # this aggregate blends M.4 toward 85 for 1050 companies with no FDA
            # jurisdiction, credits FDA as a source for 1431, raises the
            # contributing source count, and leaves every check in this repo green.
            #
            # Decide each source's absence case BEFORE rebuilding. See
            # claude/FINDING-the-weak-source-blend-layer-is-entirely-inert-and-two-collectors-score-absence-as-perfect.md
            #
            # Note also the bare `except: pass` below: if this file is missing or malformed,
            # ext = {} and every blend silently skips, exactly as if the sources had no
            # data. Same shape as claude/FINDING-the-engine-swallows-a-broken-subsignal-store.md
            ext_file = Path("data/subsignals/extended/all_extended.json")
            if ext_file.exists():
                all_ext = json.load(open(ext_file))
                ext = all_ext.get(ticker.upper(), {})
                # typed tables withheld 2026-12-02 (decided by Aaron). PAY_RATIOS, GRI_REPORTERS, SBTI_STATUS, BBB_*, FTC_ACTIONS,
                # EEOC_DATA and CHARITY_LEVELS are dicts typed into extended_pipelines.py, never refreshed, no
                # date or link per record: the rule CDP was withheld under (#117). They return from fetched sources.
                ext = {k: v for k, v in (ext or {}).items() if k not in ['gri', 'sbti', 'bbb', 'ftc', 'eeoc', 'pay_ratio', 'charity','insider']}   # insider: typed INSIDER_FLAGS, 2026-12-09
        except:
            pass

    D_H, h_detail, h_src = score_h_dimension(
        sec_h, job_data, industry,
        patents=ext.get("patents"), sic=sic, ticker=ticker, sec_m=sec_m)
    D_U, u_detail, u_src = score_u_dimension(
        sec_u, glassdoor_data, industry, ss,
        ticker=ticker, company_name=company_name,
        osha=ext.get("osha"),
        dol=ext.get("dol"),
        bbb=ext.get("bbb"),
        eeoc=ext.get("eeoc"))
    D_M, m_detail, m_src = score_m_dimension(
        sec_m, epa_data, glassdoor_data, industry, ss,
        ticker=ticker, company_name=company_name,
        ftc=ext.get("ftc"),
        eeoc=ext.get("eeoc"),
        fda=ext.get("fda"),
        pay_ratio=ext.get("pay_ratio"),
        insider=ext.get("insider"))
    D_A, a_detail, a_src = score_a_dimension(
        sec_data.get("a_signals", {}) if sec_data else {},
        epa_data, cdp_data, industry, ss,
        ticker=ticker, company_name=company_name,
        sbti=ext.get("sbti"))
    D_N, n_detail, n_src = score_n_dimension(
        sec_n, cdp_data, epa_data, industry,
        gri=ext.get("gri"), ticker=ticker)

    # v1.2x Layered: weak-blend adjustment block removed — folded into sub-signals.
    # Charity adjustment removed in v1.0.2 — U.5 removed, charity uses editorial
    # curator labels per Pass 2A. Will be reintroduced post-Pass-3 if grounded
    # moral-courage signal exists.
    
    # ═══ ALGORITHMIC HARM INDEX — Cross-cutting penalty ═══
    algo_harm = compute_algo_harm(ticker)
    # Algorithmic Harm Index out of the score on 2026-12-01: five hand-typed judgments per ticker (ALGO_HARM_DATA, 2026-03-19), no sources or dates.
    # Flags and components are still computed and published as context; no penalty is applied.
    algo_harm["penalties"] = {k: 0 for k in algo_harm["penalties"]}
    if algo_harm["has_harm"]:
        p = algo_harm["penalties"]
        D_H = clamp(D_H + p["H"])
        D_U = clamp(D_U + p["U"])
        D_M = clamp(D_M + p["M"])
        D_N = clamp(D_N + p["N"])

    # ═══ HARM DOCUMENTATION — Direct M dimension penalty ═══
    # Public-record harm: settlements, deaths, concealment.
    # Same pattern as AHI but only M dimension (harm = market/product issue).
    harm_doc = compute_harm_penalty(ticker, company_name)
    # Harm Documentation out of the score on 2026-12-01: a hand-curated file frozen since April, unbounded penalties (to -102), industry-wide death counts.
    # Flags and components are still computed and published as context; no penalty is applied.
    harm_doc["penalties"] = {k: 0 for k in harm_doc["penalties"]}
    if harm_doc["has_harm"]:
        D_M = clamp(D_M + harm_doc["penalties"]["M"])

    # ═══ HEARTBEAT DECAY — Direct H dimension penalty (v1.2.1) ═══════════
    # Critical decay penalizes H heavily — often trips the floor rule
    # (any dim < 42 → cap at 50). Same architectural pattern as HD on M.
    # Replaces the previous practice of separate index-level filters with
    # score-as-ground-truth.
    decay_pen = compute_decay_penalty(ticker)
    # 2026-12-01: the decay penalty no longer changes the score (decided by Aaron). The decay index
    # counts routine 8-K filings and news keywords, tracks company size, and put about 96 of the 104
    # companies with D_H under 42 below the floor. decay_pen is still computed so decay_level and
    # decay_index are recorded and published beside the grade as an alert.
    # MEASUREMENT-decay-penalises-143-companies-on-routine-8k-counts-and-news-keywords.md

    # Dimensions from measured sub-signals only 2026-12-22 (v1.17.0): each dimension is the plain mean of its sub-signals
    # with real data. A dimension without any stays 50, a placeholder that does not enter the composite. This replaces
    # the diluted means above; every penalty applied to them is zero since 2026-12-01.
    for _detail in (h_detail, u_detail):
        for _k in NOT_YET_SCORED:
            _detail.pop(_k, None)
    INDUSTRY_DERIVED.difference_update(NOT_YET_SCORED)
    ABSENCE_DERIVED.difference_update(NOT_YET_SCORED)
    _all = {**h_detail, **u_detail, **m_detail, **a_detail, **n_detail}
    _dim = {d: [v for k, v in _all.items() if k[0] == d and (v != 50 or k in MEASURED_BY_SOURCE)
                and k not in INDUSTRY_DERIVED and k not in ABSENCE_DERIVED] for d in "HUMAN"}
    D_H, D_U, D_M, D_A, D_N = (sum(_dim[d]) / len(_dim[d]) if _dim[d] else 50 for d in "HUMAN")
    _measured_dims = "".join(d for d in "HUMAN" if _dim[d])

    # Round dimensions after all adjustments
    D_H, D_U, D_M, D_A, D_N = round_score(D_H), round_score(D_U), round_score(D_M), round_score(D_A), round_score(D_N)

    composite, floor_triggered, balance_floor_triggered, triggering_dim = compute_composite(D_H, D_U, D_M, D_A, D_N, _measured_dims)
    grade, satire = get_hi_grade(composite)
    all_sources = sorted(set(h_src + u_src + m_src + a_src + n_src)) or ["Defaults"]

    all_details = {**h_detail, **u_detail, **m_detail, **a_detail, **n_detail}
    # A value that is not 50 still is not evidence if an industry constant produced it.
    # one measured rule 2026-12-10, measured by source 2026-12-16: not 50 OR measured from a source (H.1 on its
    # group median), and never industry- or absence-derived. real_count is the size of the same set.
    _real = {k for k, v in all_details.items()
             if (v != 50 or k in MEASURED_BY_SOURCE) and k not in INDUSTRY_DERIVED and k not in ABSENCE_DERIVED}
    real_count = len(_real)

    hw_flags = []
    rpe = sec_h.get("revenue_per_employee")
    # v1.3.0: no baseline -> no accusation. Never flag on a guessed median.
    # 2026-11-27: HW.1 retired. Revenue per employee above 4x the industry median is the low
    # side of the domain H.1 and H.3 reject as not credible (RPE_RATIO_LO). Of 111 flags, 32
    # were local-currency revenue printed as dollars and the rest were business models:
    # refiners, distributors, royalty pharma, REITs, platforms. None reads a claim, and
    # humanwashing is a claim. MEASUREMENT-32-of-111-hw1-flags-are-a-currency-labelled-as-dollars.md
    displacement = sec_h.get("displacement_signal")
    if displacement and displacement > 30:
        hw_flags.append("HW.2: R&D growth significantly outpacing headcount")
    if job_data and job_data.get("h_signals", {}).get("ai_ratio", 0) >= 0.35:
        hw_flags.append("HW.3: AI roles dominate job postings (>35%)")
    if epa_data and epa_data.get("a_signals", {}).get("total_violations_3yr", 0) > 20:
        hw_flags.append("HW.4: Significant environmental violations")
    if cdp_data and cdp_data.get("n_signals", {}).get("cdp_non_responder"):
        # Only penalize companies large enough that CDP disclosure is expected
        headcount_val = sec_h.get("headcount")
        if isinstance(headcount_val, dict): headcount_val = headcount_val.get("value", 0)
        rpe_val = sec_h.get("revenue_per_employee") or 0
        est_revenue = (headcount_val or 0) * rpe_val
        if est_revenue > 1_000_000_000 or (headcount_val or 0) > 10000:
            hw_flags.append("HW.5: Refuses CDP climate disclosure (large company)")
    
    # Add algo harm flags
    algo_flags = []
    if algo_harm["has_harm"]:
        algo_flags = [f"AH: {f}" for f in algo_harm["flags"][:3]]  # Top 3 flags
        hw_flags.extend(algo_flags)

    # Add harm documentation flags (v1.2y-hw-cleanup: filter out "Products:" — they're context, not harm evidence)
    if harm_doc.get("has_harm"):
        harm_flags = [f"HD: {f}" for f in harm_doc.get("flags", [])[:3]
                      if not f.strip().startswith("Products:")]
        hw_flags.extend(harm_flags)


    record = {
        "company": company_name, "ticker": ticker, "industry": industry, "sic": sic,
        "sic_description": sec_data.get("n_signals", {}).get("sic_description", "") if sec_data else "",
        "D_H": D_H, "D_U": D_U, "D_M": D_M, "D_A": D_A, "D_N": D_N,
        "composite": composite, "hi_grade": grade, "satire": satire,
        "floor_triggered": floor_triggered, "balance_floor": balance_floor_triggered, "triggering_dimension": triggering_dim,
        "confidence": _compute_confidence(real_count, len(all_details)), "spec_version": "1.17.0",
        # Industry label withheld 2026-12-08: every branch that adds "Industry" is a withheld table; the label is not a source.
        "data_sources": _pub_sources(all_sources),
        "industry_group_code": ff30_group(sic) if sic else None,   # industry_group 2026-12-09
        "industry_group": ff30_name(ff30_group(sic)) if sic else None,
        # Published beside the score, never folded into it: the complaint volume a
        # resolution-based U.1 cannot express. Equifax resolves slightly better than
        # its published benchmark AND carries about a third of every complaint CFPB
        # receives. Both are true. A reader gets to see both.
        "cfpb_disclosure": (ss.get("cfpb", {}).get("raw") or {}).get("disclosure"),
        "signal_coverage": f"{real_count}/{len(all_details)} sub-signals with real data",
        # The provenance real_count is computed FROM, published instead of discarded.
        # Both sets are cleared at the top of this function and populated across the
        # seven add/discard sites above, so they describe this company and no other.
        # Until 2026-10-28 only the count shipped: nothing outside the engine could
        # tell WHICH sub-signals a coverage figure had excluded, so every per-sub-signal
        # coverage claim in RUBRIC was unverifiable from the published file and an
        # instrument built to check them over-counted on 991 of 1,045 rows using a
        # `v != 50` proxy. See claude/FINDING-the-engine-computes-provenance-and-
        # discards-it.md, which named this fix on 2026-10-14.
        # No spec bump: this moves no score, and the stamp is paired to the formula.
        # Sorted so a nightly diff shows real changes rather than set iteration order.
        "industry_derived": sorted(INDUSTRY_DERIVED),
        # one measured rule 2026-12-10: absent = everything real_count does not count, so the lists agree with signal_coverage.
        "absence_derived": sorted(k for k in all_details if k not in _real and k not in INDUSTRY_DERIVED),
        "measured_subsignals": sorted(_real),
        "humanwashing_flags": hw_flags,
        "algo_harm": algo_harm,
        "harm_documentation": harm_doc,
        "genome": {
            "H": {"scores": h_detail, "sources": _pub_sources(h_src)},
            "U": {"scores": u_detail, "sources": _pub_sources(u_src)},
            "M": {"scores": m_detail, "sources": _pub_sources(m_src)},
            "A": {"scores": a_detail, "sources": _pub_sources(a_src)},
            "N": {"scores": n_detail, "sources": _pub_sources(n_src)},
        },
        "worker_pay": _worker_pay_fact(ticker),
        "key_signals": {
            "headcount": sec_h.get("headcount", {}).get("value") if isinstance(sec_h.get("headcount"), dict) else None,
            "headcount_change_pct": sec_h.get("headcount_change_pct"),
            "revenue_per_employee": rpe,
            "displacement_signal": displacement,
            "ai_hiring_ratio": job_data.get("h_signals", {}).get("ai_ratio") if job_data else None,
            "glassdoor_rating": glassdoor_data.get("u_signals", {}).get("overall_rating") if glassdoor_data else None,
            "cdp_climate": cdp_data.get("a_signals", {}).get("cdp_climate_letter") if cdp_data else None,
            "epa_violations": epa_data.get("a_signals", {}).get("total_violations_3yr") if epa_data else None,
        },
    }
    
    # Compute Gold HI Grade per v1.1.0 rule. Decay data isn't available at record-build
    # time (engine runs before heartbeat_monitor); api_server attaches decay and re-evaluates
    # at serve time. Engine writes Gold based on dimensions+evidence only; momentum gate
    # passes by default and api_server may flip it to False if decay is warning/critical.
    is_gold, gates = check_hi_certified(record, decay_data=None)
    record["hi_balanced"] = is_gold
    record["hi_balanced_gates"] = gates  # for audit drill-down per AUDIT_TRAIL §2
    return record


def main():
    import argparse
    parser = argparse.ArgumentParser(description="HI. HUMAN Scoring Engine v2")
    parser.add_argument("--sec", default="data/sec")
    parser.add_argument("--epa", default="data/epa")
    parser.add_argument("--cdp", default="data/cdp")
    parser.add_argument("--jobs", default="data/jobs")
    parser.add_argument("--glassdoor", default="data/glassdoor")
    parser.add_argument("--output", default="data/scores")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print("HI. Scoring Engine v2 — Loading data sources")
    print("=" * 60)

    sec_records = load_source(args.sec)
    epa_records = load_source(args.epa)
    cdp_records = load_source(args.cdp)
    job_records = load_source(args.jobs)
    gd_records = load_source(args.glassdoor)

    print(f"  SEC EDGAR:  {len(sec_records)} companies")
    print(f"  EPA ECHO:   {len(epa_records)} companies")
    print("  BLS:        no consumer (H.2 is a declared prior; see RUBRIC H.2)")
    print(f"  CDP:        {len(cdp_records)} companies")
    print(f"  Job Boards: {len(job_records)} companies")
    print(f"  Glassdoor:  {len(gd_records)} companies")

    sec_idx = index_by_company(sec_records)
    epa_idx = index_by_company(epa_records)
    cdp_idx = index_by_company(cdp_records)
    job_idx = index_by_company(job_records)
    gd_idx = index_by_company(gd_records)

    # Build master company list using normalized names to prevent duplicates
    all_companies = set()
    for idx in [sec_idx, epa_idx, cdp_idx, job_idx, gd_idx]:
        for key in idx:
            if not key.startswith("ticker:"):
                # normalize_name() strips " group" and then " international" in the same
                # pass, so "AMERICAN INTERNATIONAL GROUP, INC." left a key of just
                # "american" — and the engine scored the leftover as its own company
                # (composite 39, 2 of 19 signals, no ticker, industry "default"). The
                # record it came from is always in the universe under its full name too,
                # so dropping the generic remnant loses nothing. v1.8.1 refused to match
                # on a bare generic word; v1.8.2 refuses to create one.
                _k = canon_name(key) or normalize_name(key)
                if _k and _k not in _CANON_TOO_GENERIC:
                    all_companies.add(_k)

    print(f"\n  Total unique companies: {len(all_companies)}")
    print("=" * 60)

    all_scores = []
    # each company scored once (2026-12-02). Before, every name key was scored on its own and the dedupe
    # below kept whichever record had more data_sources, discarding the other whole: Alphabet published
    # either its SEC side or its Glassdoor side, and a change to any source could flip which. Now keys
    # are grouped by ticker (share classes mapped to one) and each group is scored once, taking for each
    # source the first good match among its keys.
    _SHARE_CLASS = {"GOOG": "GOOGL", "Z": "ZG", "FOX": "FOXA", "NWS": "NWSA", "BRK.A": "BRK.B", "BRK-A": "BRK.B",
                    "BRK-B": "BRK.B", "LEN.B": "LEN", "LEN-B": "LEN", "HEI.A": "HEI", "HEI-A": "HEI",
                    "BF.A": "BF.B", "BF-A": "BF.B", "BF-B": "BF.B", "MOG.B": "MOG.A", "MOG-B": "MOG.A",
                    "MOG-A": "MOG.A", "CMCSK": "CMCSA", "FB": "META"}

    def _better(a, b):
        if a and not (isinstance(a, dict) and a.get("error")):
            return a
        if b and not (isinstance(b, dict) and b.get("error")):
            return b
        return a or b

    _groups, _order = {}, []
    for company_lower in sorted(all_companies):
        ticker = ""
        norm = normalize_name(company_lower)
        for idx in [sec_idx, epa_idx, cdp_idx, job_idx, gd_idx]:
            for key in [company_lower, norm]:
                if key in idx and idx[key].get("ticker"):
                    ticker = _prefer_ticker(ticker, idx[key]["ticker"])
                    break
            if ticker: break

        sec = find_match(company_lower, ticker, sec_idx)
        epa = find_match(company_lower, ticker, epa_idx)
        cdp = find_match(company_lower, ticker, cdp_idx)
        job = find_match(company_lower, ticker, job_idx)
        gd = find_match(company_lower, ticker, gd_idx)

        name = company_lower.title()
        for source in [sec, epa, cdp, job, gd]:
            if source:
                name = source.get("company", name)
                ticker = _prefer_ticker(ticker, source.get("ticker"))

        name_check = name.lower().strip()
        for check in [
            name_check,
            name_check.split(',')[0].strip(),
            name_check.replace(' inc.', '').replace(' inc', '').replace(' corp.', '').replace(' corp', '').replace(' llc', '').replace(' ltd', '').replace(' company', '').replace(' corporation', '').replace(' incorporated', '').strip(),
            name_check.replace('(the)', '').replace('the ', '').strip().rstrip('.,'),
        ]:
            check = check.strip().rstrip('.,')
            if check in CANONICAL_NAMES:
                name = CANONICAL_NAMES[check]
                break

        if sec and sec.get("error") and not any([epa, cdp, job, gd]):
            continue

        ticker = _SHARE_CLASS.get((ticker or "").upper(), ticker)
        gkey = ("ticker", ticker.upper()) if ticker else ("name", company_lower)
        if gkey not in _groups:
            _groups[gkey] = {"name": name, "ticker": ticker, "src": [sec, epa, cdp, job, gd], "keys": [company_lower]}
            _order.append(gkey)
        else:
            _g = _groups[gkey]
            _g["keys"].append(company_lower)
            if not _better(_g["src"][0], None) and _better(sec, None):
                _g["name"] = name          # the official (SEC) name wins over a Glassdoor or CDP label
            _g["src"] = [_better(a, b) for a, b in zip(_g["src"], [sec, epa, cdp, job, gd])]

    _merged = [_groups[k] for k in _order if len(_groups[k]["keys"]) > 1]
    print(f"\n  Name variants scored as one company: {len(_merged)} groups")
    for _g in _merged:
        _have = [n for n, s in zip(["SEC", "EPA", "CDP", "jobs", "Glassdoor"], _g["src"]) if s and not (isinstance(s, dict) and s.get("error"))]
        print(f"    {_g['ticker']:8s} {_g['name'][:30]:30s} keys {_g['keys']}  sources {_have}")

    for gkey in _order:
        _g = _groups[gkey]
        name, ticker = _g["name"], _g["ticker"]
        sec, epa, cdp, job, gd = _g["src"]
        result = score_company(name, ticker, sec, epa, cdp, job, gd)
        all_scores.append(result)
        sources = ", ".join(result["data_sources"])
        print(f"  {result['hi_grade']:12s} {result['composite']:5.1f}  {name:30s}  [{sources}]")

    all_scores.sort(key=lambda x: x.get("composite", 0), reverse=True)

    # Deduplicate by ticker AND normalized name — keep the record with the most data sources
    import re
    def norm_for_dedup(name):
        n = name.lower().strip()
        n = n.replace('&', ' and ')
        n = re.sub(r'[,.\-\'\"()\[\]]', ' ', n)
        n = re.sub(r'\s+', ' ', n).strip()
        if n.endswith(' s'): n = n[:-2].strip()
        if n.startswith('the '): n = n[4:]
        for _pass in range(2):
            for s in [' incorporated', ' corporation', ' international', ' technologies', ' technology',
                      ' enterprises', ' solutions', ' platforms', ' provisions', ' holdings', ' group',
                      ' company', ' inc', ' corp', ' llc', ' ltd', ' co', ' plc', ' sa', ' ag', ' nv', ' se']:
                if n.endswith(s): n = n[:-len(s)].strip()
        return n

    seen_tickers = {}
    seen_names = {}
    deduped = []
    dupes_removed = 0

    for s in all_scores:
        t = s.get("ticker", "")
        name = s.get("company", "")
        norm = norm_for_dedup(name)
        is_dupe = False

        # Check ticker dupe
        if t and t in seen_tickers:
            existing = seen_tickers[t]
            if len(s.get("data_sources", [])) > len(existing.get("data_sources", [])):
                deduped.remove(existing)
                seen_tickers[t] = s
                seen_names[norm] = s
                deduped.append(s)
            dupes_removed += 1
            is_dupe = True
        # Check name dupe
        elif norm and norm in seen_names:
            existing = seen_names[norm]
            # v1.2.0 fix: prefer ticker-bearing entries over seed entries.
            # When a scored record (with ticker) collides on normalized name with
            # a seed record (no ticker), the ticker entry should ALWAYS win
            # regardless of raw data_sources count, otherwise we orphan the ticker
            # and drop a Tier-1 company from the scored universe.
            s_has_ticker = bool(s.get("ticker"))
            e_has_ticker = bool(existing.get("ticker"))
            s_sources = len(s.get("data_sources", []))
            e_sources = len(existing.get("data_sources", []))
            should_replace = False
            if s_has_ticker and not e_has_ticker:
                should_replace = True
            elif s_has_ticker == e_has_ticker and s_sources > e_sources:
                should_replace = True
            if should_replace:
                deduped.remove(existing)
                seen_names[norm] = s
                if t: seen_tickers[t] = s
                deduped.append(s)
            dupes_removed += 1
            is_dupe = True

        if not is_dupe:
            if t: seen_tickers[t] = s
            if norm: seen_names[norm] = s
            deduped.append(s)
    
    all_scores = deduped
    if dupes_removed:
        print(f"\n  Deduplication: removed {dupes_removed} duplicate records")

    outfile = output_dir / "all_scores.json"
    with open(outfile, "w") as f:
        json.dump(all_scores, f, indent=2)

    print(f"\n{'=' * 60}")
    print(f"SCORING COMPLETE — {len(all_scores)} companies")
    print(f"{'=' * 60}")

    grades = {}
    for s in all_scores:
        g = s.get("hi_grade", "?")
        grades[g] = grades.get(g, 0) + 1
    for g in ["A", "B", "C", "D", "F"]:
        if g in grades: print(f"  {g}: {grades[g]}")

    source_counts = {}
    for s in all_scores:
        for src in s.get("data_sources", []):
            source_counts[src] = source_counts.get(src, 0) + 1
    print(f"\n  Data source coverage:")
    for src, count in sorted(source_counts.items(), key=lambda x: -x[1]):
        print(f"    {src}: {count} companies")

    flagged = [s for s in all_scores if s.get("humanwashing_flags")]
    if flagged:
        print(f"\n  Humanwashing flags: {len(flagged)} companies")
        for s in flagged[:10]:
            print(f"    {s['company']}: {'; '.join(s['humanwashing_flags'][:2])}")

    balance_capped = [s for s in all_scores if s.get("balance_floor")]
    if balance_capped:
        print(f"\n  ⚖ Balance floor (capped at C): {len(balance_capped)} companies")
        for s in balance_capped[:10]:
            print(f"    {s['company']}: {s['triggering_dimension']} below 42")

    print(f"\n  Output: {outfile}")


if __name__ == "__main__":
    main()
