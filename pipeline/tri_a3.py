#!/usr/bin/env python3
"""A.3 from EPA's Toxics Release Inventory (TRI). DECISION-a3-is-toxic-releases-from-tri-by-its-own-parent-field-only-lowering.md

    python3 tri_a3.py                                  # nightly: data/gov/tri_companies.json and data/gov/tri_a3.json
    python3 tri_a3.py --out ~/.hi_cache/tri/dry        # dry run: writes there, the repo is untouched

Stage 1, only when EPA publishes a newer reporting year (or the companies file or this version is new):
  - the US basic data file from EPA's Envirofacts download service, newest year that exists
  - each facility-chemical row is attributed by EPA's STANDARD PARENT CO NAME (else PARENT CO NAME); if that names
    none of our companies, by STANDARD FOREIGN PARENT CO NAME (else FOREIGN PARENT CO NAME); else by
    data/reference/tri_parent_aliases.csv, an alias used only when SEC full-text search finds the subsidiary's name
    in the parent's own annual report filed since 2022. Exact name key only; a name matching two of our rows is
    not used.
  - per company: facilities, on-site releases (lb; grams converted), of which carcinogens, of which underground
    injection
  - domicile from the SEC business address (reused from data/gov/ghgrp_companies.json when it has the company)
Stage 2, every night (no EPA download):
  - revenue = SEC revenue per employee x headcount, only where H.1's input check passes
  - intensity = on-site lb / revenue in $M
  - reference = median intensity of US-domiciled companies with checked revenue in the company's Fama-French 30 group
    when there are 8 or more, else of all of them
  - A.3 = max(20, min(50, 50 + 15 log10(reference / intensity))): 15 points per tenfold, 20 at 100x the reference. TRI sees only reporting US facilities, so the
    intensity is a lower bound: it can lower A.3, never raise it. 50 is not measured.
"""
import argparse
import collections as C
import csv
import json
import math
import re
import statistics as st
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

VERSION = "tri_a3.py v1.2"   # v1.1: intensity not rounded before log; v1.2: 15 points per tenfold (decided 2026-12-11)
URL = "https://data.epa.gov/efservice/downloads/tri/mv_tri_basic_download/{y}_US/csv"
UA = {"User-Agent": "HI Score Bot hi@thehibalance.org"}
US = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
         "OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY".split())
PEER_MIN, FLOOR, SLOPE = 8, 20, 15
ALIAS_SINCE = "2022-01-01"
G_PER_LB = 453.59237
RULE = "A.3 = max(20, min(50, 50 + 15*log10(reference / intensity))); intensity = TRI on-site lb / $M revenue; below 50 is measured"

ap = argparse.ArgumentParser()
ap.add_argument("--out", help="write here instead of data/gov (dry run)")
ap.add_argument("--cache", default=str(Path.home() / ".hi_cache" / "tri"))
ap.add_argument("--refresh", action="store_true", help="redo stage 1 even if no newer year exists")
ap.add_argument("--year", type=int, help="build this reporting year (only with --out: a review dry run)")
args = ap.parse_args()
if args.year and not args.out:
    sys.exit("--year builds an unreviewed year: use it with --out. To approve a year, change EPA_APPROVED_YEARS in scoring_engine.py.")
OUT = Path(args.out).expanduser() if args.out else Path("data/gov")
OUT.mkdir(parents=True, exist_ok=True)
CACHE = Path(args.cache).expanduser()
CACHE.mkdir(parents=True, exist_ok=True)
F_CO, F_A3 = OUT / "tri_companies.json", OUT / "tri_a3.json"
if args.out and not F_CO.exists() and Path("data/gov/tri_companies.json").exists():
    F_CO.write_text(Path("data/gov/tri_companies.json").read_text())


def get(url, timeout=120):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception:
            if i == 2:
                raise
            time.sleep(3 * (i + 1))


def sec_json(url):
    time.sleep(0.15)
    return json.loads(get(url, 60))


def gkey(x):
    from name_matching import normalize
    x = re.sub(r"^\s*the\s+", "", str(x), flags=re.I)
    x = re.sub(r"\bcos\b\.?", "companies", x, flags=re.I)
    return normalize(x)


def load_sec():
    raw = json.load(open("data/sec/all_companies.json"))
    recs = raw if isinstance(raw, list) else (raw.get("companies") or list(raw.values()))
    return {str(r["ticker"]).upper(): r for r in recs if isinstance(r, dict) and r.get("ticker") and r.get("company")}


def approved_year(name):
    """EPA_APPROVED_YEARS[name] from scoring_engine.py (read, not imported). EPA years 2026-12-16."""
    import ast
    t = (Path(__file__).resolve().parent / "scoring_engine.py").read_text()
    m = re.search(r"^EPA_APPROVED_YEARS\s*=\s*(\{[^}]*\})", t, re.M)
    return ast.literal_eval(m.group(1)).get(name) if m else None


def published(y):
    """True if EPA serves a TRI file for year y, from its first megabyte only (no full download)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(URL.format(y=y), headers=UA), timeout=120) as r:
            return len(r.read(1_000_001)) > 1_000_000
    except Exception:
        return False


def fetch_year(y):
    """The US file for year y into the cache, or None if EPA has not published it."""
    f = CACHE / f"tri_{y}_us.csv"
    if f.exists() and f.stat().st_size > 1_000_000:
        return f
    try:
        with urllib.request.urlopen(urllib.request.Request(URL.format(y=y), headers=UA), timeout=900) as r, open(f, "wb") as out:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                out.write(b)
    except Exception as e:
        print(f"   {y}: not available ({type(e).__name__})")
        f.unlink(missing_ok=True)
        return None
    if f.stat().st_size <= 1_000_000:
        print(f"   {y}: only {f.stat().st_size} bytes, not published")
        f.unlink(missing_ok=True)
        return None
    return f


def verify_alias(sub_name, parent_cik):
    q = urllib.parse.quote(f'"{sub_name}"')
    best = None
    for form in ("10-K", "20-F", "40-F"):
        try:
            d = sec_json(f"https://efts.sec.gov/LATEST/search-index?q={q}&forms={form}"
                         f"&dateRange=custom&startdt={ALIAS_SINCE}&enddt={date.today().isoformat()}")
        except Exception:
            continue
        for h in (d.get("hits") or {}).get("hits") or []:
            s = h.get("_source") or {}
            filed = str(s.get("file_date") or "")
            if filed >= ALIAS_SINCE and int(parent_cik) in [int(c) for c in s.get("ciks") or [] if str(c).isdigit()]:
                ev = {"form": s.get("form") or form, "filed": filed, "accession": s.get("adsh"), "file": h.get("_id")}
                if best is None or filed > best["filed"]:
                    best = ev
    return best


# ── stage 1 ─────────────────────────────────────────────────────────────────────────────────────────
def stage1(f, year):
    import pandas as pd
    df = pd.read_csv(f, dtype=str, low_memory=False, encoding="latin-1")
    df.columns = [re.sub(r"^\s*\d+\.\s+", "", str(c)).strip().upper() for c in df.columns]
    need = ["TRIFD", "FRS ID", "PARENT CO NAME", "STANDARD PARENT CO NAME", "FOREIGN PARENT CO NAME",
            "STANDARD FOREIGN PARENT CO NAME", "CARCINOGEN", "UNIT OF MEASURE", "ON-SITE RELEASE TOTAL"]
    miss = [c for c in need if c not in df.columns]
    if miss:
        raise RuntimeError(f"TRI {year} file lacks {miss}; columns are {list(df.columns)}")
    uic = [c for c in df.columns if c.startswith("5.4.") and "UNDERGROUND" in c] or \
          [c for c in df.columns if c.startswith("5.4") and "UNDERGROUND" in c]
    num = lambda s: pd.to_numeric(s, errors="coerce").fillna(0.0)
    to_lb = df["UNIT OF MEASURE"].fillna("").str.lower().str.startswith("gram").map({True: 1 / G_PER_LB, False: 1.0})
    df["_on"] = num(df["ON-SITE RELEASE TOTAL"]) * to_lb
    df["_uic"] = sum(num(df[c]) for c in uic) * to_lb if uic else 0.0
    df["_carc"] = df["_on"].where(df["CARCINOGEN"].fillna("").str.upper().str.startswith("Y"), 0.0)
    pick = lambda a, b: df[a].fillna("").str.strip().where(df[a].fillna("").str.strip() != "", df[b].fillna("").str.strip())
    df["_p"], df["_fp"] = pick("STANDARD PARENT CO NAME", "PARENT CO NAME"), pick("STANDARD FOREIGN PARENT CO NAME", "FOREIGN PARENT CO NAME")
    print(f"   {f.name}: {len(df):,} rows, {df['TRIFD'].nunique():,} facilities, on-site {df['_on'].sum() / 1e9:.2f} bn lb")

    sec = load_sec()
    key2t = C.defaultdict(set)
    for t, r in sec.items():
        key2t[gkey(r["company"])].add(t)
    one = lambda name: (lambda ts: next(iter(ts)) if len(ts) == 1 else None)(key2t.get(gkey(name), set())) if name else None
    names = set(df["_p"]) | set(df["_fp"])
    hit = {n: one(n) for n in names if n}
    amb = sorted(n for n in names if n and len(key2t.get(gkey(n), ())) > 1)
    df["_t"] = df["_p"].map(hit)
    df["_how"] = df["_t"].notna().map({True: "parent", False: None})
    fp = df["_t"].isna() & df["_fp"].map(hit).notna()
    df.loc[fp, "_t"], df.loc[fp, "_how"] = df.loc[fp, "_fp"].map(hit), "foreign parent"

    tick = sec_json("https://www.sec.gov/files/company_tickers.json")
    cik = {str(v["ticker"]).upper().replace("-", "."): int(v["cik_str"]) for v in tick.values()}
    aliases = []
    ap_ = Path("data/reference/tri_parent_aliases.csv")
    for row in (csv.DictReader(open(ap_)) if ap_.exists() else []):
        p, t = row["parent_name"].strip(), row["ticker"].strip().upper()
        rows_ = df["_t"].isna() & ((df["_p"] == p) | (df["_fp"] == p))
        ev, st_ = None, "used"
        if not rows_.any():
            st_ = "parent name not in this year's file, or already matched"
        elif t not in sec:
            st_ = "ticker not one of ours"
        elif t not in cik:
            st_ = "no SEC CIK for ticker"
        else:
            ev = verify_alias(row.get("subsidiary_name_in_filing") or p, cik[t])
            if ev:
                df.loc[rows_, "_t"], df.loc[rows_, "_how"] = t, "alias"
            else:
                st_ = "not found in the parent's annual reports since 2022: not used"
        aliases.append({"parent_name": p, "ticker": t, "status": st_, "evidence": ev, "reason": row.get("reason")})
        print(f"   alias {p[:42]:42} -> {t:6} {st_}{'  ' + ev['form'] + ' ' + ev['filed'] if ev else ''}")

    m = df[df["_t"].notna()]
    print(f"   our companies {m['_t'].nunique()} ({dict(C.Counter(m.drop_duplicates('_t')['_how']))} by first route); "
          f"facilities {m['TRIFD'].nunique():,}; parent names matching two of ours (not used) {amb[:6]}")
    um = df[df["_t"].isna() & (df["_p"] != "")].groupby("_p")["_on"].sum().sort_values(ascending=False).head(25)
    print("   largest unmatched parents (lb): " + "; ".join(f"{p} {v / 1e6:,.1f}M" for p, v in um.items()))

    ghg = json.load(open("data/gov/ghgrp_companies.json"))["companies"] if Path("data/gov/ghgrp_companies.json").exists() else {}
    cos = {}
    for t, s in m.groupby("_t"):
        dom = (ghg.get(t) or {}).get("business_state_or_country")
        if dom is None and t in cik:
            try:
                dom = ((sec_json(f"https://data.sec.gov/submissions/CIK{cik[t]:010d}.json").get("addresses") or {})
                       .get("business") or {}).get("stateOrCountry")
            except Exception:
                dom = None
        cos[t] = {"company": sec[t]["company"], "facilities": int(s["TRIFD"].nunique()), "onsite_lb": round(float(s["_on"].sum()), 1),
                  "carcinogen_lb": round(float(s["_carc"].sum()), 1), "underground_lb": round(float(s["_uic"].sum()) if uic else 0.0, 1),
                  "routes": sorted(set(s["_how"])), "parents": sorted(set(s["_p"]) - {""})[:10],
                  "business_state_or_country": dom, "us_domiciled": (dom in US) if dom else None}
    meta = {"source": "EPA Toxics Release Inventory, basic data file (US)", "data_year": year, "file": URL.format(y=year),
            "attribution": "STANDARD PARENT CO NAME, then STANDARD FOREIGN PARENT CO NAME, then reviewed aliases; exact name key",
            "aliases": aliases, "ambiguous_names": amb, "underground_columns": uic,
            "generated": date.today().isoformat(), "collector": VERSION}
    with open(F_CO, "w") as fh:
        json.dump({"meta": meta, "companies": cos}, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(f"   wrote {F_CO} ({len(cos)} companies; domicile known {sum(c['us_domiciled'] is not None for c in cos.values())}, "
          f"not US {sorted(t for t, c in cos.items() if c['us_domiciled'] is False)})")


# ── stage 2 ─────────────────────────────────────────────────────────────────────────────────────────
def stage2():
    import scoring_engine as se
    d = json.load(open(F_CO))
    meta, cos = d["meta"], d["companies"]
    sec = load_sec()
    rows = {}
    for t, c in cos.items():
        s = sec.get(t) or {}
        h = s.get("h_signals") or {}
        rpe, hc = h.get("revenue_per_employee"), se._hc_value(h)
        sic = (s.get("n_signals") or {}).get("sic")
        rec = {"company": c["company"], "onsite_lb": c["onsite_lb"], "facilities": c["facilities"], "us_domiciled": c["us_domiciled"],
               "industry_group_code": se.ff30_group(sic) if sic else None, "revenue_usd": None, "lb_per_musd": None, "a3": None}
        if not c["onsite_lb"]:
            rec["status"] = "no on-site releases"
        elif not (isinstance(rpe, (int, float)) and isinstance(hc, (int, float)) and hc > 0):
            rec["status"] = "no SEC revenue"
        elif not se._rpe_inputs_ok(t, rpe, hc):
            rec["status"] = "revenue not confirmed by Yahoo (H.1 input check)"
        else:
            rev = float(rpe) * float(hc)
            # not rounded before use: a few pounds over billions of revenue rounds to 0 and broke log2 (v1.1)
            rec.update({"revenue_usd": round(rev), "lb_per_musd": c["onsite_lb"] / (rev / 1e6), "status": "intensity"})
        rows[t] = rec
    pool = [r for r in rows.values() if r["lb_per_musd"] and r["us_domiciled"]]
    by = C.defaultdict(list)
    for r in pool:
        by[r["industry_group_code"]].append(r["lb_per_musd"])
    gmed = {g: (st.median(v), len(v)) for g, v in by.items() if g and len(v) >= PEER_MIN}
    amed = (st.median(r["lb_per_musd"] for r in pool), len(pool)) if pool else None
    for t, r in rows.items():
        if r["status"] != "intensity" or not amed:
            continue
        g = r["industry_group_code"]
        (ref, n), kind = (gmed[g], g) if g in gmed and gmed[g][0] > 0 else (amed, "all")
        if not (ref > 0 and r["lb_per_musd"] > 0):
            r["status"] = "reference or intensity is zero (not measured)"
            continue
        v = round(max(FLOOR, min(50.0, 50 + SLOPE * math.log10(ref / r["lb_per_musd"]))), 1)   # 20 at 100x the reference
        r.update({"reference": round(ref, 4), "reference_group": kind, "reference_n": n, "a3": v,
                  "status": "measured" if v < 50 else "at or below reference (not measured)"})
    out = {"source": f"EPA TRI, reporting year {meta['data_year']}", "data_year": meta["data_year"], "companies_file": F_CO.name,
           "rule": RULE, "peer_min": PEER_MIN, "reference_pool": "US-domiciled (SEC business address), revenue confirmed by H.1's input check",
           "group_medians": {g: {"median": round(m_, 4), "n": n} for g, (m_, n) in sorted(gmed.items())},
           "all_median": {"median": round(amed[0], 4), "n": amed[1]} if amed else None,
           "rule_doc": "DECISION-a3-is-toxic-releases-from-tri-by-its-own-parent-field-only-lowering.md",
           "generated": date.today().isoformat(), "collector": VERSION, "counts": dict(C.Counter(r["status"] for r in rows.values()))}
    for r in rows.values():
        if isinstance(r.get("lb_per_musd"), float):
            r["lb_per_musd"] = float(f"{r['lb_per_musd']:.6g}")
    with open(F_A3, "w") as fh:
        json.dump({"meta": out, "companies": rows}, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(f"   stage 2: {out['counts']}")
    print(f"   group medians {out['group_medians']}; all {out['all_median']}")
    ms = sorted((r["a3"], t, r["reference_group"]) for t, r in rows.items() if r["status"] == "measured")
    print(f"   measured {len(ms)}: " + ", ".join(f"{t} {v}" + ("" if g != "all" else "*") for v, t, g in ms))
    print("   (* = scored against the all-company median, its group has fewer than 8)")
    print(f"   wrote {F_A3}")


print(f"TRI A.3 ({VERSION})")
old = json.load(open(F_CO))["meta"] if F_CO.exists() else {}
have = old.get("data_year")
# EPA years 2026-12-16: build only the approved year (or --year in a dry run); a newer year waits for review.
APPROVED = approved_year("TRI")
want = args.year or APPROVED
if not want:
    print("   no approved TRI year in scoring_engine.py EPA_APPROVED_YEARS: stage 1 skipped")
elif args.refresh or have != want or old.get("collector") != VERSION:
    f = fetch_year(want)
    if f:
        print(f"   stage 1: reporting year {want}" + (" (review dry run)" if args.year else " (approved)"))
        stage1(f, want)
    else:
        print(f"   TRI {want} could not be downloaded: keeping {have}")
else:
    print(f"   TRI {have} is the approved year and is built: stage 1 skipped")
if not args.out and APPROVED and published(APPROVED + 1):
    print(f"   REVIEW: EPA has published TRI {APPROVED + 1}; the approved year is {APPROVED}. Dry run:")
    print(f"      python3 tri_a3.py --year {APPROVED + 1} --out ~/.hi_cache/tri/review_{APPROVED + 1}")
if not F_CO.exists():
    print("   no TRI companies file: A.3 stays unmeasured")
    sys.exit(0)
stage2()
