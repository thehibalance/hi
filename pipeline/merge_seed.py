#!/usr/bin/env python3
"""
HI. Seed Merger — Merges hand-scored private companies with API-sourced scores.

Runs automatically as part of run_all.py after scoring engine.
- Public companies: scored fresh from 34 APIs (daily)
- Private companies: from seed-data.js (refreshed quarterly)

Usage:
  python3 merge_seed.py
  python3 merge_seed.py --seed ../human-edge/lib/seed-data.js --scores data/scores/all_scores.json
"""

import json, re, os, sys
from pathlib import Path
from datetime import datetime


def parse_seed_js(seed_path):
    """Parse seed-data.js (JavaScript) into Python list."""
    with open(seed_path) as f:
        js = f.read()
    
    start = js.index('[')
    end = js.index('];') + 1
    raw = js[start:end]
    
    # Strip JS comments and trailing commas
    raw = re.sub(r'//.*?\n', '\n', raw)
    raw = re.sub(r'/\*.*?\*/', '', raw, flags=re.DOTALL)
    raw = re.sub(r',\s*([}\]])', r'\1', raw)
    
    return json.loads(raw)


def normalize(name):
    """Normalize company name for matching."""
    n = name.lower().strip()
    # Remove common suffixes
    for s in [' inc.', ' inc', ' corp.', ' corp', ' llc', ' ltd.', ' ltd',
              ' co.', ' co', ' plc', ' sa', ' ag', ' se', ' nv',
              ' group', ' holdings', ' company', ' companies',
              ', inc.', ', inc', ', corp.', ', corp', ', llc']:
        n = n.replace(s, '')
    # Remove parentheticals
    n = re.sub(r'\s*\(.*?\)', '', n)
    # Remove slashes (like "Alphabet / Google")
    n = re.sub(r'\s*/\s*', ' ', n)
    return n.strip()


# Known name mappings: seed name → pipeline name patterns
NAME_MAP = {
    "alphabet / google": ["alphabet"],
    "alphabet": ["alphabet"],
    "ibm": ["international business machines"],
    "tiktok / bytedance": ["bytedance"],
    "meta / facebook": ["meta platforms"],
    "activision blizzard (microsoft)": ["microsoft"],  # owner's measured grade (decided 2026-11-29)
    "x / twitter": ["x corp", "twitter"],
    "ring (amazon)": ["amazon"],  # owner's measured grade (decided 2026-11-29); "ring" matched BrightSpring
    "one medical (amazon)": ["amazon"],  # owner's measured grade (decided 2026-11-29)
    "zara / inditex": ["inditex", "industria de diseno"],
    "37signals / basecamp": ["37signals", "basecamp"],
    "automattic / wordpress": ["automattic"],
    "ikea / ingka group": ["ikea", "ingka"],
    "ben & jerry's": ["ben jerry", "ben & jerry"],  # The Magnum Ice Cream Company since Dec 2025, not Unilever
    "kellanova / wk kellogg": ["kellanova", "kellogg"],
    "block (square)": ["block"],
    "whole foods market": ["whole foods", "amazon"],
    "zappos": ["amazon"],  # owner's measured grade (decided 2026-11-29)
    "ups": ["united parcel"],
    "exxonmobil": ["exxon mobil"],
    "lowe's": ["lowes", "lowe"],
    "mcdonald's": ["mcdonald"],
    "trader joe's": ["trader joe"],  # owned by Aldi Nord; ALDI in the US is Aldi Sud
    "annie's homegrown": ["annies", "annie", "general mills"],
    "burt's bees": ["burts bees", "burt", "clorox"],
    "newman's own": ["newmans own", "newman"],
    "levi strauss & co.": ["levi strauss", "levi"],
    "samsung electronics": ["samsung"],
    "shell plc": ["shell"],
    "bp": ["bp plc", "british petroleum"],
    "toyota": ["toyota motor"],
    "subaru": ["subaru corp", "fuji heavy"],
    "rivian": ["rivian automotive"],
    "accenture": ["accenture plc"],
    "deloitte": ["deloitte touche"],
    "unilever": ["unilever plc", "unilever nv"],
    "hp inc.": ["hp inc", "hewlett"],
    "dell technologies": ["dell tech"],
    "lyft": ["lyft inc"],
    "doordash": ["doordash inc"],
    "instacart": ["maplebear"],
    "robinhood": ["robinhood markets"],
    "beyond meat": ["beyond meat inc"],
    "impossible foods": ["impossible"],
    "oatly": ["oatly group"],
    "warby parker": ["warby parker inc"],
    "allbirds": ["allbirds inc"],
    "lululemon": ["lululemon athletica"],
    "gap inc.": ["gap inc"],
    "nordstrom": ["nordstrom inc"],
    "coursera": ["coursera inc"],
    "duolingo": ["duolingo inc"],
    "chegg": ["chegg inc"],
    "nintendo": ["nintendo co"],
    "danone": ["danone sa"],
    "h&m": ["hennes", "h & m"],
    "spacex": ["space exploration"],
    "dropbox": ["dropbox inc"],
    "stripe": ["stripe inc"],
    "valve corporation": ["valve corp"],
    "the new york times": ["new york times"],
    "the guardian": ["guardian media", "guardian news"],
    "fidelity investments": [],  # FMR LLC, private; "fidelity" matched Fidelity National Financial
    "vanguard": ["vanguard group"],
    "seventh generation": ["seventh gen", "unilever"],
    "kaiser permanente": ["kaiser"],
    "mayo clinic": ["mayo"],
    "wegmans": ["wegmans food"],
    "publix": ["publix super"],
    "aldi": ["aldi inc", "aldi us"],
    "biogen": ["biogen inc"],
    "moderna": ["moderna inc"],
    "reuters / thomson reuters": ["thomson reuters"],
    "aspiration": ["aspiration partners"],
    "amalgamated bank": ["amalgamated"],
}


import re

_SEED_TRAILING = {"inc", "incorporated", "corp", "corporation", "co", "company", "companies", "ltd",
                  "limited", "plc", "llc", "lp", "holdings", "holding", "group", "sa", "nv", "ag", "ab",
                  "se", "de", "md", "mn", "ut", "ma", "new"}


def _raw_words(name):
    """Lower-case words of the raw name; apostrophes dropped so "Lowe's" is "lowes"."""
    s = (name or "").lower().replace("\u2019", "").replace("'", "")
    for a, b in (("p.l.c.", "plc"), ("n.v.", "nv"), ("s.a.", "sa"), ("a.g.", "ag")):
        s = s.replace(a, b)
    return [w for w in re.split(r"[^a-z0-9]+", s) if w]


def _seed_tokens(name):
    """_raw_words without a leading "the" or trailing corporate words."""
    t = _raw_words(name)
    while t and t[0] == "the":
        t = t[1:]
    while t and t[-1] in _SEED_TRAILING:
        t = t[:-1]
    return t


def find_match(seed_name, pipeline_names):
    """Match a seed company to a pipeline company, or return None.

    2026-11-29: exact normalized name, then NAME_MAP by exact key, then whole-word prefix, then
    joined prefix. The raw-substring and first-word fallbacks paired 17 seeds with unrelated
    companies (Wikimedia -> ATI Inc, Associated Press -> Associated Banc-Corp) and handed their
    domains over. FINDING-the-seed-matcher-paired-17-seeds-with-unrelated-companies-and-ap-is-a-fossil.md
    """
    norm_seed = normalize(seed_name)

    # Direct normalized match
    for pname in pipeline_names:
        if norm_seed == normalize(pname):
            return pname

    # NAME_MAP: only when the seed IS the key; each value must begin the company's name as whole
    # words, tried in the listed order.
    for map_key, map_vals in NAME_MAP.items():
        if norm_seed != normalize(map_key):
            continue
        for v in map_vals:
            vt = _seed_tokens(v)
            for pname in pipeline_names:
                pt = _seed_tokens(pname)
                if vt and (pt[:len(vt)] == vt or (len("".join(vt)) >= 6 and "".join(pt).startswith("".join(vt)))):
                    return pname
        break  # no listed value found: fall through to the whole-word rules

    # Whole-word prefix: one name's words begin the other's ("Microsoft" / "Microsoft Corporation").
    st = _seed_tokens(seed_name)
    if st:
        for pname in pipeline_names:
            pt = _seed_tokens(pname)
            if not pt:
                continue
            short = st if len(st) <= len(pt) else pt
            if (len(short) >= 2 or len("".join(short)) >= 4) and (pt[:len(st)] == st or st[:len(pt)] == pt):
                return pname
        # Joined prefix, 5+ letters ("ExxonMobil" / "Exxon Mobil Corporation").
        sd = "".join(st)
        if len(sd) >= 5:
            for pname in pipeline_names:
                if "".join(_seed_tokens(pname)).startswith(sd):
                    return pname
    return None


_OSHA_ITA_SEED = None


def _osha_ita_seed(ticker, name):
    """A seed row's OSHA ITA U.2 record from data/gov/osha_ita_u2_2024.json, or None.

    Keyed exactly as osha_ita_u2.py writes it: ticker, else company name. Only records whose status
    begins "scored" count. A missing file means no OSHA data; a corrupt one raises, because a silent
    fallback would publish the typed value as though nothing were wrong.
    """
    global _OSHA_ITA_SEED
    if _OSHA_ITA_SEED is None:
        _p = Path(__file__).resolve().parent / "data" / "gov" / "osha_ita_u2_2024.json"
        try:
            with open(_p) as _f:
                _OSHA_ITA_SEED = json.load(_f).get("companies", {})
        except FileNotFoundError:
            _OSHA_ITA_SEED = {}
    _k = (ticker or "").strip() or (name or "").strip()
    _r = _OSHA_ITA_SEED.get(_k)
    if _r and str(_r.get("status", "")).startswith("scored") and _r.get("score") is not None:
        return _r
    return None


def seed_to_pipeline(seed_entry):
    """Convert a seed-data.js entry to pipeline-compatible score format."""
    h = seed_entry.get("h", 50)
    u = seed_entry.get("u", 50)
    m = seed_entry.get("m", 50)
    a = seed_entry.get("a", 50)
    n = seed_entry.get("n", 50)
    # 2026-11-28: where OSHA measured this company, U.2 is OSHA's score, not the typed U.
    # The typed value still fills U.1, U.3, U.4, and D_U is their mean with U.2, as for engine
    # rows. Trader Joe's: OSHA 9.2 against a typed 75. VERIFICATION-LOG-the-first-nightly-after-95-to-102.md
    u_scores = {"U.1": u, "U.2": u, "U.3": u, "U.4": u}
    _osha = _osha_ita_seed(seed_entry.get("ticker"), seed_entry.get("name"))
    if _osha:
        u_scores["U.2"] = float(_osha["score"])
        u = round(sum(u_scores.values()) / 4, 1)
    
    composite = round((h + u + m + a + n) / 5)
    
    # Determine industry from tags
    tags = seed_entry.get("tags", [])
    industry_map = {
        "tech": "tech", "technology": "tech", "software": "tech", "ai": "tech",
        "retail": "retail", "e-commerce": "retail", "grocery": "retail",
        "food": "food", "beverage": "food", "restaurant": "food",
        "healthcare": "healthcare", "pharma": "healthcare", "biotech": "healthcare",
        "finance": "finance", "banking": "finance", "fintech": "finance",
        "energy": "energy", "oil": "energy", "solar": "energy", "renewable": "energy",
        "automotive": "auto", "ev": "auto", "car": "auto",
        "media": "media", "news": "media", "publishing": "media",
        "manufacturing": "manufacturing", "industrial": "manufacturing",
        "apparel": "retail", "fashion": "retail", "clothing": "retail",
        "outdoor": "retail", "footwear": "retail",
        "consulting": "finance", "defense": "defense",
        "telecom": "telecom", "telecommunications": "telecom",
        "gaming": "media", "entertainment": "media",
    }
    industry = "default"
    for tag in tags:
        if tag.lower() in industry_map:
            industry = industry_map[tag.lower()]
            break
    
    # Balance floor check
    dims = [h, u, m, a, n]
    balance_floor = any(d < 42 for d in dims)
    # 2026-11-28: the engine's floor rule caps seed rows too. Before, a seed row could be
    # flagged and still publish above 50 (Internet Archive 72, Associated Press 60).
    if balance_floor:
        composite = min(composite, 50)
    triggering = None
    if balance_floor:
        dim_labels = ["H", "U", "M", "A", "N"]
        triggering = dim_labels[dims.index(min(dims))]
    
    # HI Balanced — not set here; api_server::check_hi_balanced computes this at serve time
    # against the current threshold (previous hardcoded threshold removed as part of
    # threshold-drift fix per AUDIT_TRAIL.md Pass 2B).
    hi_balanced = False  # will be recomputed at query time by api_server.check_hi_balanced
    
    # Humanwashing flags
    hw_flags = []
    
    return {
        "company": seed_entry["name"],
        "ticker": seed_entry.get("ticker", ""),
        "industry": industry,
        "sic": "",
        "sic_description": "",
        "D_H": h, "D_U": u, "D_M": m, "D_A": a, "D_N": n,
        "composite": composite,
        "hi_grade": "scored",
        "hi_balanced": hi_balanced,
        "satire": "",
        "floor_triggered": balance_floor,
        "balance_floor": balance_floor,
        "triggering_dimension": triggering,
        "confidence": "Estimated from public reporting",
        "data_sources": ["Manual Scoring"] + (["OSHA"] if _osha else []),
        "signal_coverage": "Estimated from public reporting",
        "humanwashing_flags": hw_flags,
        "algo_harm": {"has_harm": False, "algo_harm_score": 0, "flags": []},
        # Genome matches v1.0.2 signal schema: H.4, U.5, N.1, N.3, N.4 removed.
        # Seed entries have no sub-signal granularity — all sub-signals equal dimension score,
        # and genome is explicitly labeled "Seed Estimate" so frontend can display accordingly.
        "genome": {
            "H": {"scores": {"H.1": h, "H.2": h, "H.3": h, "H.5": h}, "sources": ["Seed Estimate"]},
            "U": {"scores": dict(u_scores), "sources": ["Seed Estimate"] + (["OSHA"] if _osha else [])},
            "M": {"scores": {"M.1": m, "M.2": m, "M.3": m, "M.4": m, "M.5": m}, "sources": ["Seed Estimate"]},
            "A": {"scores": {"A.1": a, "A.2": a, "A.3": a, "A.4": a}, "sources": ["Seed Estimate"]},
            "N": {"scores": {"N.2": n, "N.5": n}, "sources": ["Seed Estimate"]},
        },
        "key_signals": {},
        "domains": seed_entry.get("domains", []),
        "tags": tags,
        "notes": seed_entry.get("notes", ""),
        "_source": "seed",
    }


def main():
    import argparse
    parser = argparse.ArgumentParser(description="HI. Seed Merger")
    parser.add_argument("--seed", default="../human-edge/lib/seed-data.js", help="Path to seed-data.js")
    parser.add_argument("--scores", default="data/scores/all_scores.json", help="Path to pipeline scores")
    parser.add_argument("--output", default="data/scores/all_scores.json", help="Output path (overwrites)")
    args = parser.parse_args()
    
    print("═══ HI. Seed Merger ═══")
    
    # Load pipeline scores
    scores_path = Path(args.scores)
    if not scores_path.exists():
        print(f"  No scores at {scores_path}. Run scoring engine first.")
        return
    
    pipeline = json.load(open(scores_path))
    pipeline_valid = [s for s in pipeline if not s.get("error") and s.get("composite", 0) > 0]
    pipeline_names = {s["company"]: s for s in pipeline_valid}
    print(f"  Pipeline: {len(pipeline_valid)} companies")
    
    # Load seed
    seed_path = Path(args.seed)
    if not seed_path.exists():
        print(f"  No seed at {seed_path}. Skipping merge.")
        return
    
    seed = parse_seed_js(str(seed_path))
    print(f"  Seed: {len(seed)} companies")
    
    # Match and merge
    matched = 0
    added = 0
    enriched = 0
    
    for s in seed:
        name = s.get("name", "")
        match = find_match(name, pipeline_names)
        
        if match:
            # Already in pipeline — enrich with seed domains if missing
            existing = pipeline_names[match]
            if not existing.get("domains") and s.get("domains"):
                existing["domains"] = s["domains"]
                enriched += 1
            if not existing.get("tags") and s.get("tags"):
                existing["tags"] = s.get("tags", [])
            matched += 1
        else:
            # Not in pipeline — convert and add
            converted = seed_to_pipeline(s)
            pipeline.append(converted)
            added += 1
    
    # Save merged output
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    json.dump(pipeline, open(output_path, "w"), indent=2)
    
    total = len([s for s in pipeline if not s.get("error") and s.get("composite", 0) > 0])
    print(f"\n  Results:")
    print(f"    Matched (already in pipeline): {matched}")
    print(f"    Added (private/missing):       {added}")
    print(f"    Enriched with domains:         {enriched}")
    print(f"    Total companies now:           {total}")
    print(f"\n  ✓ Saved to {output_path}")


if __name__ == "__main__":
    main()
