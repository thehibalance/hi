#!/usr/bin/env python3
"""A.1 from EPA's Greenhouse Gas Reporting Program (GHGRP). DECISION-a1-is-epa-ghgrp-2023-and-only-lowers-like-m2.md

    python3 ghgrp_a1.py                      # nightly: writes data/gov/ghgrp_companies.json and data/gov/ghgrp_a1.json
    python3 ghgrp_a1.py --out ~/.hi_cache/ghgrp/dry     # dry run: writes there, the repo is untouched

Stage 1, only when EPA publishes a new file (or the companies file is missing):
  - finds the newest "parent company" .xlsb and "<year>_data_summary_spreadsheets.zip" on EPA's data-sets page
  - facility emissions from every direct-emission sheet (not Suppliers, CO2 Injection or Sequestration, which
    are not the facility's own emissions); a facility on two sheets counts once, at the larger value
  - parents matched to our companies (data/sec/all_companies.json) by exact name key only, plus
    data/reference/ghgrp_parent_aliases.csv; an alias is used only when SEC full-text search finds the
    subsidiary's name in the parent's own annual report filed since 2022, and the newest such filing is
    recorded as its evidence
  - company tCO2e = sum of facility emissions x the parent's ownership percent (equity share)
  - domicile from the SEC business address (data.sec.gov submissions), used only to build the reference
Stage 2, every night (cheap, no EPA download):
  - revenue = SEC revenue per employee x headcount, used only where H.1's input check passes
  - intensity = tCO2e / revenue in $M
  - reference = median intensity of US-domiciled companies with checked revenue in the company's Fama-French
    30 group when there are 8 or more, else of all of them
  - A.1 = max(20, min(50, 50 + 15 log2(reference / intensity))). GHGRP only sees large US facilities, so its
    intensity is a lower bound: it can lower A.1, never raise it. 50 is not measured.
"""
import argparse
import collections as C
import csv
import io
import json
import math
import re
import statistics as st
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

VERSION = "ghgrp_a1.py v1.1"   # v1.1: alias evidence must be an annual report filed since 2022
PAGE = "https://www.epa.gov/ghgreporting/data-sets"
UA = {"User-Agent": "HI Score Bot hi@thehibalance.org"}
SKIP_SHEETS = re.compile(r"supplier|injection|sequestration|industry type|faq", re.I)
US = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
         "OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY".split())   # SEC stateOrCountry codes for US addresses
PEER_MIN = 8
ALIAS_SINCE = "2022-01-01"     # an alias needs evidence from a recent annual report, not a decade-old one
FLOOR, SLOPE = 20, 15
RULE = "A.1 = max(20, min(50, 50 + 15*log2(reference / intensity))); below 50 is measured"

ap = argparse.ArgumentParser()
ap.add_argument("--out", help="write here instead of data/gov (dry run)")
ap.add_argument("--cache", default=str(Path.home() / ".hi_cache" / "ghgrp"))
ap.add_argument("--refresh", action="store_true", help="redo stage 1 even if EPA's files are unchanged")
ap.add_argument("--year", type=int, help="build this reporting year (only with --out: a review dry run)")
args = ap.parse_args()
if args.year and not args.out:
    sys.exit("--year builds an unreviewed year: use it with --out. To approve a year, change EPA_APPROVED_YEARS in scoring_engine.py.")
OUT = Path(args.out).expanduser() if args.out else Path("data/gov")
OUT.mkdir(parents=True, exist_ok=True)
CACHE = Path(args.cache).expanduser()
CACHE.mkdir(parents=True, exist_ok=True)
F_CO = OUT / "ghgrp_companies.json"
F_A1 = OUT / "ghgrp_a1.json"
if args.out and not F_CO.exists() and Path("data/gov/ghgrp_companies.json").exists():
    F_CO.write_text(Path("data/gov/ghgrp_companies.json").read_text())


def get(url, timeout=180):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception:
            if i == 2:
                raise
            time.sleep(3 * (i + 1))


def cached(url):
    f = CACHE / Path(urllib.parse.urlparse(url).path).name
    if not f.exists() or f.stat().st_size == 0:
        f.write_bytes(get(url))
    return f


def gkey(x):
    """name_matching.normalize(), plus two GHGRP habits: a leading "The" and "COS" for "Companies"."""
    from name_matching import normalize
    x = re.sub(r"^\s*the\s+", "", str(x), flags=re.I)
    x = re.sub(r"\bcos\b\.?", "companies", x, flags=re.I)
    return normalize(x)


def load_sec():
    raw = json.load(open("data/sec/all_companies.json"))
    recs = raw if isinstance(raw, list) else (raw.get("companies") or list(raw.values()))
    return {str(r["ticker"]).upper(): r for r in recs if isinstance(r, dict) and r.get("ticker") and r.get("company")}


# ── stage 1 ─────────────────────────────────────────────────────────────────────────────────────────
def approved_year(name):
    """EPA_APPROVED_YEARS[name] from scoring_engine.py (read, not imported). EPA years 2026-12-16."""
    import ast
    t = (Path(__file__).resolve().parent / "scoring_engine.py").read_text()
    m = re.search(r"^EPA_APPROVED_YEARS\s*=\s*(\{[^}]*\})", t, re.M)
    return ast.literal_eval(m.group(1)).get(name) if m else None


def find_files():
    html = get(PAGE, 60).decode("utf-8", "ignore")
    abs_ = lambda l: ("https://www.epa.gov" + l) if l.startswith("/") else l
    parents = sorted({abs_(l) for l in re.findall(r'href="([^"]*parent_company[^"]*\.xlsb?)"', html, re.I)})
    zips = {}
    for l in re.findall(r'href="([^"]*?(\d{4})_data_summary_spreadsheets\.zip)"', html, re.I):
        zips[int(l[1])] = abs_(l[0])
    if not parents or not zips:
        raise RuntimeError(f"EPA page changed: parent files {parents}, summary zips {sorted(zips)}")
    # EPA years 2026-12-16: the approved year's file (or --year in a dry run), not the newest; a newer one waits.
    approved = approved_year("GHGRP")
    year = args.year or approved
    if not year:
        raise RuntimeError("no approved GHGRP year in scoring_engine.py EPA_APPROVED_YEARS")
    if not args.out and approved and max(zips) > approved:
        print(f"   REVIEW: EPA lists GHGRP {max(zips)}; the approved year is {approved}. Dry run:")
        print(f"      python3 ghgrp_a1.py --year {max(zips)} --out ~/.hi_cache/ghgrp/review_{max(zips)}")
    if year not in zips:
        raise RuntimeError(f"EPA's page has no {year} summary file (it lists {sorted(zips)})")
    return parents[-1], zips[year], year


def facility_emissions(zip_path, year):
    import pandas as pd
    z = zipfile.ZipFile(zip_path)
    nm = next(n for n in z.namelist() if str(year) in n and n.lower().endswith(".xlsx"))
    book = pd.read_excel(io.BytesIO(z.read(nm)), sheet_name=None, header=None)
    em, sheets = {}, {}
    for sh, raw in book.items():
        if SKIP_SHEETS.search(str(sh)):
            continue
        h = next((i for i in range(min(40, len(raw))) if raw.iloc[i].astype(str).str.contains("Facility Id", case=False).any()), None)
        if h is None:
            continue
        t = raw.iloc[h + 1:].copy()
        t.columns = [str(c).strip() for c in raw.iloc[h]]
        idc = next(c for c in t.columns if re.search(r"facility id", c, re.I))
        ec = next((c for c in t.columns if re.search(r"total reported", c, re.I) and re.search(r"emission", c, re.I)), None)
        if ec is None:
            raise RuntimeError(f"sheet {sh!r} has no 'total reported ... emissions' column: {list(t.columns)}")
        n = 0
        for i, e in zip(pd.to_numeric(t[idc], errors="coerce"), pd.to_numeric(t[ec], errors="coerce")):
            if pd.notna(i) and pd.notna(e):
                em[int(i)] = max(em.get(int(i), 0.0), float(e))
                n += 1
        sheets[str(sh)] = {"facilities": n, "column": ec}
    return em, sheets, nm


def sec_json(url):
    time.sleep(0.15)                       # SEC asks for at most 10 requests a second
    return json.loads(get(url, 60))


def verify_alias(sub_name, parent_cik):
    """The subsidiary's exact name in one of the parent's own annual reports (10-K, 20-F, 40-F) filed since 2022,
    via SEC full-text search. The newest such filing is returned as the evidence."""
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
            if filed < ALIAS_SINCE:           # the date filter is checked here too, not only trusted to the query
                continue
            if int(parent_cik) in [int(c) for c in s.get("ciks") or [] if str(c).isdigit()]:
                ev = {"form": s.get("form") or form, "filed": filed, "accession": s.get("adsh"), "file": h.get("_id")}
                if best is None or filed > best["filed"]:
                    best = ev
    return best


def stage1(parent_url, zip_url, year):
    import pandas as pd
    print(f"   stage 1: {parent_url}\n            {zip_url} (reporting year {year})")
    em, sheets, nm = facility_emissions(cached(zip_url), year)
    print(f"   facilities with emissions {len(em):,} from {nm}: " + ", ".join(f"{k} {v['facilities']}" for k, v in sheets.items()))
    df = pd.read_excel(cached(parent_url), sheet_name=str(year), engine="pyxlsb")
    df.columns = [str(c).strip() for c in df.columns]
    FID, PARENT, PCT = "GHGRP FACILITY ID", "PARENT COMPANY NAME", "PARENT CO. PERCENT OWNERSHIP"
    for c in (FID, PARENT, PCT):
        if c not in df.columns:
            raise RuntimeError(f"parent sheet {year} has no {c!r}: {list(df.columns)}")
    df[FID] = pd.to_numeric(df[FID], errors="coerce")
    df[PCT] = pd.to_numeric(df[PCT], errors="coerce")
    nparents = df.groupby(FID)[PARENT].nunique()

    sec = load_sec()
    key2t = C.defaultdict(set)
    for t, r in sec.items():
        key2t[gkey(r["company"])].add(t)
    tickers_json = sec_json("https://www.sec.gov/files/company_tickers.json")
    cik = {str(v["ticker"]).upper().replace("-", "."): int(v["cik_str"]) for v in tickers_json.values()}

    link, ambiguous = {}, []
    for p in df[PARENT].dropna().unique():
        ts = key2t.get(gkey(p))
        if ts and len(ts) == 1:
            link[p] = (next(iter(ts)), "exact", None)
        elif ts:
            ambiguous.append((p, sorted(ts)))
    aliases = []
    ap_ = Path("data/reference/ghgrp_parent_aliases.csv")
    for row in (csv.DictReader(open(ap_)) if ap_.exists() else []):
        p, t = row["parent_name"].strip(), row["ticker"].strip().upper()
        st_ = "used"
        ev = None
        if p not in set(df[PARENT]):
            st_ = "parent name not in this year's file"
        elif t not in sec:
            st_ = "ticker not one of ours"
        elif p in link:
            st_ = f"already an exact match to {link[p][0]}"
        elif t not in cik:
            st_ = "no SEC CIK for ticker"
        else:
            ev = verify_alias(row.get("subsidiary_name_in_filing") or p, cik[t])
            if ev:
                link[p] = (t, "alias", ev)
            else:
                st_ = "not found in the parent's annual reports: not used"
        aliases.append({"parent_name": p, "ticker": t, "status": st_, "evidence": ev, "reason": row.get("reason")})
        print(f"   alias {p[:40]:40} -> {t:6} {st_}{'  ' + ev['form'] + ' ' + str(ev['filed']) if ev else ''}")

    co = {}
    over = 0
    seen = C.Counter()
    for _, x in df[df[PARENT].isin(link)].iterrows():
        if pd.isna(x[FID]):
            continue
        fid = int(x[FID])
        pct = x[PCT]
        if pd.isna(pct):
            if nparents.get(fid, 2) != 1:
                continue
            pct = 100.0
        t, how, _ = link[x[PARENT]]
        room = 100.0 - seen[(fid, t)]           # spelling variants of one parent can list a facility twice
        if pct > room:
            over += 1
            pct = max(0.0, room)
        seen[(fid, t)] += pct
        c = co.setdefault(t, {"company": sec[t]["company"], "tco2e": 0.0, "facilities": set(), "with_emissions": set(),
                              "parents": set(), "match": set()})
        c["facilities"].add(fid)
        c["parents"].add(x[PARENT])
        c["match"].add(how)
        if fid in em:
            c["tco2e"] += em[fid] * pct / 100.0
            c["with_emissions"].add(fid)
    print(f"   our companies with a GHGRP facility {len(co)}; ownership capped at 100% on {over} rows; "
          f"parent names matching two of our companies (not used) {len(ambiguous)} {ambiguous[:5]}")

    n_dom = 0
    for t, c in co.items():
        dom = None
        if t in cik:
            try:
                s = sec_json(f"https://data.sec.gov/submissions/CIK{cik[t]:010d}.json")
                dom = ((s.get("addresses") or {}).get("business") or {}).get("stateOrCountry")
            except Exception:
                dom = None
        c["business_state_or_country"] = dom
        c["us_domiciled"] = (dom in US) if dom else None
        n_dom += dom is not None
    print(f"   domicile read for {n_dom} of {len(co)}; US {sum(1 for c in co.values() if c['us_domiciled'])}, "
          f"not US {sorted(t for t, c in co.items() if c['us_domiciled'] is False)}")

    companies = {t: {"company": c["company"], "tco2e": round(c["tco2e"]), "facilities": len(c["facilities"]),
                     "facilities_with_emissions": len(c["with_emissions"]), "parents": sorted(c["parents"]),
                     "match": sorted(c["match"]), "business_state_or_country": c["business_state_or_country"],
                     "us_domiciled": c["us_domiciled"]} for t, c in sorted(co.items())}
    meta = {"source": "EPA Greenhouse Gas Reporting Program", "data_year": year, "parent_file": parent_url,
            "summary_file": zip_url, "sheets": sheets, "aliases": aliases, "allocation": "equity share",
            "generated": date.today().isoformat(), "collector": VERSION}
    with open(F_CO, "w") as f:
        json.dump({"meta": meta, "companies": companies}, f, indent=1, sort_keys=True)
        f.write("\n")
    print(f"   wrote {F_CO} ({len(companies)} companies)")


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
        rpe = h.get("revenue_per_employee")
        hc = se._hc_value(h)
        sic = (s.get("n_signals") or {}).get("sic")
        rec = {"company": c["company"], "tco2e": c["tco2e"], "facilities": c["facilities"],
               "us_domiciled": c["us_domiciled"], "industry_group_code": se.ff30_group(sic) if sic else None,
               "revenue_usd": None, "intensity_t_per_musd": None, "a1": None}
        if not c["tco2e"]:
            rec["status"] = "no reported emissions"
        elif not (isinstance(rpe, (int, float)) and isinstance(hc, (int, float)) and hc > 0):
            rec["status"] = "no SEC revenue"
        elif not se._rpe_inputs_ok(t, rpe, hc):
            rec["status"] = "revenue not confirmed by Yahoo (H.1 input check)"
        else:
            rev = float(rpe) * float(hc)
            rec["revenue_usd"] = round(rev)
            rec["intensity_t_per_musd"] = round(c["tco2e"] / (rev / 1e6), 3)
            rec["status"] = "intensity"
        rows[t] = rec
    ref_pool = {t: r for t, r in rows.items() if r["intensity_t_per_musd"] and r["us_domiciled"]}
    by_g = C.defaultdict(list)
    for r in ref_pool.values():
        by_g[r["industry_group_code"]].append(r["intensity_t_per_musd"])
    group_med = {g: (st.median(v), len(v)) for g, v in by_g.items() if g and len(v) >= PEER_MIN}
    all_med = (st.median(r["intensity_t_per_musd"] for r in ref_pool.values()), len(ref_pool)) if ref_pool else None
    for t, r in rows.items():
        if r["status"] != "intensity" or not all_med:
            continue
        g = r["industry_group_code"]
        (ref, n), kind = (group_med[g], g) if g in group_med else (all_med, "all")
        v = round(max(FLOOR, min(50.0, 50 + SLOPE * math.log2(ref / r["intensity_t_per_musd"]))), 1)
        r.update({"reference": round(ref, 3), "reference_group": kind, "reference_n": n, "a1": v,
                  "status": "measured" if v < 50 else "at or below reference (not measured)"})
    out_meta = {"source": f"EPA GHGRP, reporting year {meta['data_year']}", "data_year": meta["data_year"],
                "companies_file": F_CO.name, "rule": RULE, "peer_min": PEER_MIN,
                "reference_pool": "US-domiciled (SEC business address), revenue confirmed by H.1's input check",
                "group_medians": {g: {"median": round(m, 3), "n": n} for g, (m, n) in sorted(group_med.items())},
                "all_median": {"median": round(all_med[0], 3), "n": all_med[1]} if all_med else None,
                "rule_doc": "DECISION-a1-is-epa-ghgrp-2023-and-only-lowers-like-m2.md",
                "generated": date.today().isoformat(), "collector": VERSION,
                "counts": dict(C.Counter(r["status"] for r in rows.values()))}
    with open(F_A1, "w") as f:
        json.dump({"meta": out_meta, "companies": rows}, f, indent=1, sort_keys=True)
        f.write("\n")
    print(f"   stage 2: {out_meta['counts']}")
    print(f"   group medians {out_meta['group_medians']}; all {out_meta['all_median']}")
    m = sorted((r["a1"], t) for t, r in rows.items() if r["status"] == "measured")
    print(f"   measured {len(m)}: " + ", ".join(f"{t} {v}" for v, t in m))
    print(f"   wrote {F_A1}")


print(f"GHGRP A.1 ({VERSION})")
try:
    parent_url, zip_url, year = find_files()
except Exception as e:
    parent_url = None
    print(f"   EPA's page could not be read ({e}); keeping the existing companies file")
if parent_url:
    old = json.load(open(F_CO))["meta"] if F_CO.exists() else {}
    if args.refresh or not F_CO.exists() or old.get("parent_file") != parent_url or old.get("summary_file") != zip_url \
            or old.get("collector") != VERSION:
        stage1(parent_url, zip_url, year)
    else:
        print(f"   EPA's files unchanged since {old.get('generated')} (reporting year {old.get('data_year')}): stage 1 skipped")
if not F_CO.exists():
    print("   no GHGRP companies file: A.1 stays unmeasured")
    sys.exit(0)
stage2()
