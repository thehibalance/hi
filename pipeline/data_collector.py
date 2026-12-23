#!/usr/bin/env python3
"""
HI. Data Collector — All 34 Sources in One Command
Fetches fresh data from all free/public/government APIs.

Usage:
  python3 data_collector.py --all                    # Fetch everything
  python3 data_collector.py --core                   # Core 6 only (SEC, EPA, BLS, CDP, Jobs, Glassdoor)
  python3 data_collector.py --subsignals             # 6 subsignal sources
  python3 data_collector.py --extended               # 12 extended sources
  python3 data_collector.py --company "Apple Inc"    # Single company

API Keys (put in data/ directory or set env vars):
  - FINNHUB_KEY: finnhub.io (free 60 calls/min)
  - FMP_KEY: financialmodelingprep.com (free 250 calls/day)
  - FRED_KEY: fred.stlouisfed.org (free)
  - NEWSAPI_KEY: newsapi.org (free 100 calls/day)
"""

import json, os, time, re, math, sys
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

try:
    import requests
except ImportError:
    print("pip install requests --break-system-packages")
    sys.exit(1)

DATA_DIR = Path("data")
RATE_LIMIT_PAUSE = 0.3  # seconds between API calls


def load_key(name):
    """Load API key. Env vars preferred (checks 3 naming conventions), files as fallback."""
    base = name.upper().replace(".", "_")
    # Try env vars: FINNHUB_API_KEY, FINNHUB_KEY, FINNHUB
    for env_name in [f"{base}_API_KEY", f"{base}_KEY", base]:
        if os.environ.get(env_name):
            return os.environ[env_name]
    # Fall back to files (for local dev)
    for path in [DATA_DIR / f"{name}_key.txt", DATA_DIR / f"{name}.txt", Path(f"{name}_key.txt")]:
        if path.exists():
            return path.read_text().strip()
    return None


def safe_get(url, params=None, headers=None, timeout=15, _retry_count=0):
    """Rate-limited GET with bounded retry.
    
    Previously had an infinite retry loop on 429 that could deadlock threads
    when a daily quota was exhausted. Now caps at 2 retries total, then returns
    None and lets the caller fall back gracefully.
    """
    time.sleep(RATE_LIMIT_PAUSE)
    try:
        r = requests.get(url, params=params, headers=headers, timeout=timeout)
        if r.status_code == 200:
            return r.json()
        elif r.status_code == 429:
            if _retry_count >= 2:
                # Give up and let caller handle None — don't block the thread forever
                return None
            print(f"    Rate limited, waiting 15s (retry {_retry_count + 1}/2)...")
            time.sleep(15)
            return safe_get(url, params, headers, timeout, _retry_count + 1)
        else:
            return None
    except Exception as e:
        return None


# HI-PATCH:domains-from-fmp:v1
_HI_DOMAIN_CACHE = None
def _hi_domains(ticker):
    """Domain for a ticker: curated DOMAIN_MAP first, then the FMP-built cache."""
    global _HI_DOMAIN_CACHE
    if _HI_DOMAIN_CACHE is None:
        _HI_DOMAIN_CACHE = {}
        try:
            import json as _j
            from pathlib import Path as _P
            f = _P("data/domains_cache.json")
            if f.exists():
                _HI_DOMAIN_CACHE = {k.upper(): v for k, v in _j.load(open(f)).items() if v}
                print(f"  domain cache: {len(_HI_DOMAIN_CACHE)} tickers")
        except Exception as _e:
            print(f"  domain cache unavailable: {_e}")
    t = str(ticker).strip().upper()
    try:
        from sp500_domains import DOMAIN_MAP
        cur = DOMAIN_MAP.get(t) or DOMAIN_MAP.get(ticker)
        if cur:
            return list(cur) if isinstance(cur, (list, tuple)) else [cur]
    except Exception:
        pass
    d = _HI_DOMAIN_CACHE.get(t)
    return [d] if d else []


def load_company_list():
    """Load master company list from scores + universe tickers."""
    companies = []
    seen_tickers = set()
    
    # Load existing scores first
    scores_file = DATA_DIR / "scores" / "all_scores.json"
    if scores_file.exists():
        scores = json.load(open(scores_file))
        for s in scores:
            if s.get("error"):
                continue
            t = s.get("ticker", "").upper()
            companies.append({
                "name": s.get("company", ""),
                "ticker": s.get("ticker", ""),
                "industry": s.get("industry", ""),
                "sic": s.get("sic", ""),
                "domains": s.get("domains", []),
            })
            if t:
                seen_tickers.add(t)
    
    # v1.2.0 fix: build a ticker→name lookup from authoritative sources before
    # iterating universe tickers. This ensures we never pass an empty name to
    # fetch_sec(), which previously caused 353 ghost records (empty company
    # field in SEC aggregate) that scoring engine silently dropped.
    name_lookup = {}

    # Primary source: sp500_companies.SP500 — (ticker, name) tuples for full S&P 500
    try:
        from sp500_companies import SP500 as _SP500
        for _t, _n in _SP500:
            if _t and _n:
                name_lookup[_t.upper()] = _n
    except ImportError:
        pass

    # ADR fallback: major foreign filers not in sp500_companies (different SEC filing format)
    # v1.2.0 final polish: extended with UK/Asian/Indian ADRs that audit found missing
    ADR_NAMES = {
        # Asia/Pacific
        "TSM":  "Taiwan Semiconductor Manufacturing Company Limited",
        "BABA": "Alibaba Group Holding Limited",
        "PDD":  "PDD Holdings Inc.",
        "JD":   "JD.com, Inc.",
        "NTES": "NetEase, Inc.",
        "BIDU": "Baidu, Inc.",
        "TCOM": "Trip.com Group Limited",
        "TM":   "Toyota Motor Corporation",
        "SONY": "Sony Group Corporation",
        "SHOP": "Shopify Inc.",
        "SE":   "Sea Limited",
        # Indian ADRs
        "INFY": "Infosys Limited",
        "HDB":  "HDFC Bank Limited",
        "WIT":  "Wipro Limited",
        # European ADRs
        "ASML": "ASML Holding N.V.",
        "SAP":  "SAP SE",
        "STM":  "STMicroelectronics N.V.",
        "NVO":  "Novo Nordisk A/S",
        "NVS":  "Novartis AG",
        "BUD":  "Anheuser-Busch InBev SA/NV",
        # UK ADRs
        "AZN":  "AstraZeneca plc",
        "GSK":  "GSK plc",
        "SHEL": "Shell plc",
        "BP":   "BP p.l.c.",
        "BTI":  "British American Tobacco p.l.c.",
        "DEO":  "Diageo plc",
        "UL":   "Unilever PLC",
        "VOD":  "Vodafone Group Plc",
        "LYG":  "Lloyds Banking Group plc",
        "BCS":  "Barclays PLC",
        "NWG":  "NatWest Group plc",
        "WPP":  "WPP plc",
        "HSBC": "HSBC Holdings plc",
        # Australian/Mining
        "BHP":  "BHP Group Limited",
        "RIO":  "Rio Tinto plc",
        # North American
        "TD":   "Toronto-Dominion Bank",
        "RY":   "Royal Bank of Canada",
    }
    for _t, _n in ADR_NAMES.items():
        if _t not in name_lookup:
            name_lookup[_t] = _n

    # HI-PATCH:sec-index:v1
    try:
        from sec_index import load_sec_index
        _sec = load_sec_index()
        _filled = 0
        for _t, _e in _sec.items():
            if _e.get("title") and (not name_lookup.get(_t) or name_lookup.get(_t) == _t):
                name_lookup[_t] = _e["title"]
                _filled += 1
        if _filled:
            print(f"  SEC index supplied {_filled} company names")
    except Exception as _e:
        print(f"  SEC name backfill unavailable: {_e}")

    # Add universe tickers not already in scores
    try:
        from universe_tickers import get_all_tickers
        universe = get_all_tickers()
        new_count = 0
        unresolved_count = 0
        for ticker in universe:
            if ticker.upper() not in seen_tickers:
                # v1.2.0: lookup authoritative name; empty only if truly unknown
                resolved_name = name_lookup.get(ticker.upper(), "")
                if not resolved_name:
                    unresolved_count += 1
                companies.append({
                    "name": resolved_name,  # populated from sp500_companies + ADR fallback
                    "ticker": ticker,
                    "industry": "",
                    "sic": "",
                    "domains": _hi_domains(ticker),  # HI-PATCH:domains-from-fmp:v1
                })
                seen_tickers.add(ticker.upper())
                new_count += 1
        if new_count:
            print(f"  Universe tickers: {new_count} new tickers added (total: {len(companies)})")
        if unresolved_count:
            print(f"    ⚠ {unresolved_count} of those have no name in sp500_companies or ADR_NAMES — SEC will try to resolve at fetch time")
    except ImportError:
        print("  No universe_tickers.py found, using existing scores only.")

    # HI-PATCH:domains-backfill:v1
    # Companies already in all_scores.json arrive with their own domains field,
    # which is [] for everything scored before the domain cache existed. The
    # new-universe-ticker branch alone misses them — this catches every company
    # regardless of which branch created it.
    _dfill = _dfix = 0
    # HI-PATCH:domains-authoritative:v1
    # Fill empties, AND correct stored domains that disagree with FMP's live
    # profile. MRSH had inherited H&M's hm.com from a name-normalization
    # collision ("H&M" vs "MARSH & MCLENNAN"), and a wrong domain feeds another
    # company's breach history straight into the M dimension. Curated
    # DOMAIN_MAP entries are authoritative and never overridden — they carry
    # multiple domains per company (Apple has four).
    try:
        from sp500_domains import DOMAIN_MAP as _CUR
    except Exception:
        _CUR = {}
    for c in companies:
        _t = str(c.get("ticker", "")).strip().upper()
        _d = _hi_domains(_t)
        if not c.get("domains"):
            if _d:
                c["domains"] = _d
                _dfill += 1
        elif _d and _t and _t not in _CUR and c["domains"] != _d:
            print(f"    domain corrected: {_t} {c['domains']} -> {_d}")
            c["domains"] = _d
            _dfix += 1
    if _dfill or _dfix:
        print(f"  Domains: {_dfill} filled, {_dfix} corrected")

    # Also backfill any name='' entries that came from existing scores
    backfilled = 0
    for c in companies:
        if not c.get("name") and c.get("ticker"):
            resolved = name_lookup.get(c["ticker"].upper(), "")
            if resolved:
                c["name"] = resolved
                backfilled += 1
    if backfilled:
        print(f"  Name backfill: {backfilled} companies got names from sp500_companies/ADR list")
    
    if not companies:
        print("  No existing scores or universe tickers found.")
    
    return companies


# ═══════════════════════════════════════════════════════════════════════
# SOURCE 1: SEC EDGAR (free, no key, 10 req/sec)
# ═══════════════════════════════════════════════════════════════════════

SEC_HEADERS = {"User-Agent": "HI Score Bot hi@thehibalance.org", "Accept": "application/json"}

# Module-level circuit breaker flag for Finnhub daily quota exhaustion.
# When True, fetch_finnhub short-circuits to (None, None) without network calls.
_FINNHUB_EXHAUSTED = False

# ── SEC revenue v3 BEGIN (2026-12-16) ─────────────────────────────────────────────────
# v2 (2026-12-15): companyfacts `fy` is the FILING's fiscal year, so the old pick returned the oldest year of the latest
# 10-K; v2 takes the latest fiscal-year period. v3 keeps v2 as tier 1 and adds tiers used only when tier 1 has nothing
# current: the filing's own currency, IFRS (not for financial companies), utility and REIT lease revenue concepts.
_SEC_REV_CONCEPTS = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                     "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                     "RevenuesNetOfInterestExpense"]
_SEC_REV_SECONDARY = ["RegulatedAndUnregulatedOperatingRevenue", "RegulatedOperatingRevenue",
                      "RegulatedOperatingRevenueGas", "RegulatedOperatingRevenueElectric", "OperatingLeaseLeaseIncome"]
_IFRS_REV_CONCEPTS = ["Revenue", "RevenueFromContractsWithCustomers", "RevenueFromSaleOfGoods",
                      "RevenueFromRenderingOfServices"]
# v3.1 2026-12-16: 6-K too (CNI furnishes its XBRL statements on 6-K); only fiscal-year periods are read.
_SEC_ANNUAL_FORMS = ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A", "6-K", "6-K/A")


def _sec_annual(rows):
    """{period end: value} for fiscal-year periods (330-400 days), the latest-filed value per end."""
    from datetime import datetime as _dt
    best = {}
    for r in rows or []:
        try:
            d = (_dt.fromisoformat(r["end"]) - _dt.fromisoformat(r["start"])).days
        except (KeyError, ValueError, TypeError):
            continue
        if r.get("form") in _SEC_ANNUAL_FORMS and 330 <= d <= 400 and r.get("val") is not None:
            e = r["end"]
            if e not in best or (r.get("filed") or "") > (best[e].get("filed") or ""):
                best[e] = r
    return {e: float(r["val"]) for e, r in best.items()}


def _sec_current(e):
    from datetime import date as _date
    return bool(e) and (_date.today() - _date.fromisoformat(e)).days <= 730


def _sec_tier(ns, concepts, mode, bank=False):
    """(end, value, concept, currency) from one namespace: per currency unit the latest fiscal-year end, then the
    largest concept at that end (mode "largest") or the first in the list (mode "first"); banks net interest income
    + noninterest income. A current USD pick wins; otherwise the latest end in any currency."""
    units = set()
    for c in concepts + (["InterestIncomeExpenseNet", "NoninterestIncome"] if bank else []):
        units |= set(((ns.get(c) or {}).get("units") or {}).keys())
    picks = []
    for u in sorted(units):
        if not (len(u) == 3 and u.isalpha() and u.isupper()):
            continue
        col = lambda c: _sec_annual(((ns.get(c) or {}).get("units") or {}).get(u))
        per = {c: col(c) for c in concepts}
        p = None
        if bank:
            nii, nonii, rnie = col("InterestIncomeExpenseNet"), col("NoninterestIncome"), per.get("RevenuesNetOfInterestExpense", {})
            ends = set(rnie) | (set(nii) & set(nonii))
            if ends:
                e = max(ends)
                p = (e, rnie[e], "RevenuesNetOfInterestExpense", u) if e in rnie else (e, nii[e] + nonii[e], "NII+NoninterestIncome", u)
        if p is None:
            ends = {e for c in per for e in per[c]}
            if ends:
                e = max(ends)
                at = [(c, per[c][e]) for c in concepts if e in per[c]]
                c, v = at[0] if mode == "first" else max(at, key=lambda x: x[1])
                p = (e, v, c, u)
        if p:
            picks.append(p)
    if not picks:
        return None
    usd = [p for p in picks if p[3] == "USD" and _sec_current(p[0])]
    return usd[0] if usd else max(picks, key=lambda p: p[0])


def _sec_ifrs_financial(ifrs, sic=""):
    """v3.3 2026-12-21: (end, value, concept, currency) for a bank or insurer filing IFRS. RevenueAndOperatingIncome;
    else Revenue, for a bank only when below the same year's gross interest revenue (else it includes interest gross);
    insurers (SIC 63, 64) Revenue as filed. A current USD pick wins, as in _sec_tier."""
    s = str(sic or "")
    insurer = s[:2] in ("63", "64")
    col = lambda c, u: _sec_annual(((ifrs.get(c) or {}).get("units") or {}).get(u))
    units = set()
    for c in ("RevenueAndOperatingIncome", "Revenue"):
        units |= set(((ifrs.get(c) or {}).get("units") or {}).keys())
    picks = []
    for u in sorted(units):
        if not (len(u) == 3 and u.isalpha() and u.isupper()):
            continue
        rao, rev = col("RevenueAndOperatingIncome", u), col("Revenue", u)
        gross = {}
        for c in ("RevenueFromInterest", "InterestRevenueCalculatedUsingEffectiveInterestMethod"):
            for e, v in col(c, u).items():
                gross[e] = max(gross.get(e, 0), v)
        ends = set(rao) | set(rev)
        if not ends:
            continue
        e = max(ends)
        if e in rao:
            picks.append((e, rao[e], "RevenueAndOperatingIncome", u))
        elif insurer:
            picks.append((e, rev[e], "Revenue", u))
        elif gross.get(e) and 0 < rev[e] < gross[e]:
            picks.append((e, rev[e], "Revenue", u))
    if not picks:
        return None
    usd = [p for p in picks if p[3] == "USD" and _sec_current(p[0])]
    return usd[0] if usd else max(picks, key=lambda p: p[0])


def _sec_lender(g):
    """v3.3 2026-12-21: (end, value, concept, currency) for a US consumer lender or mortgage REIT: net interest income
    (positive) plus NoninterestIncome where filed. Used only after every other tier found nothing current."""
    picks = []
    for u in sorted(set(((g.get("InterestIncomeExpenseNet") or {}).get("units") or {}).keys())):
        if not (len(u) == 3 and u.isalpha() and u.isupper()):
            continue
        nii = _sec_annual(((g.get("InterestIncomeExpenseNet") or {}).get("units") or {}).get(u))
        non = _sec_annual(((g.get("NoninterestIncome") or {}).get("units") or {}).get(u))
        if not nii:
            continue
        e = max(nii)
        if nii[e] > 0:
            picks.append((e, nii[e] + non.get(e, 0), "NII+NoninterestIncome" if e in non else "InterestIncomeExpenseNet", u))
    if not picks:
        return None
    usd = [p for p in picks if p[3] == "USD" and _sec_current(p[0])]
    return usd[0] if usd else max(picks, key=lambda p: p[0])



def sec_revenue_v3(facts, sic=""):
    """(revenue in USD, period end, concept, currency, USD per unit) from companyfacts["facts"]; revenue None when
    no tier has a fiscal year ending in the last 24 months, or its currency has no rate."""
    g, ifrs = facts.get("us-gaap") or {}, facts.get("ifrs-full") or {}
    s = str(sic or "")
    tiers = [("us-gaap", _sec_tier(g, _SEC_REV_CONCEPTS, "largest", bank=s[:3] in ("602", "603")))]
    if s[:2] not in ("60", "61", "62", "63", "64"):
        tiers.append(("ifrs-full", _sec_tier(ifrs, _IFRS_REV_CONCEPTS, "first")))
    else:   # v3.3 2026-12-21: banks and insurers filing IFRS, with the net-only guard
        tiers.append(("ifrs-full", _sec_ifrs_financial(ifrs, s)))
    tiers.append(("us-gaap", _sec_tier(g, _SEC_REV_SECONDARY, "largest")))
    if s[:2] == "61" or s == "6798":   # v3.3: US consumer lenders and mortgage REITs, last
        tiers.append(("us-gaap", _sec_lender(g)))
    last = None
    for ns, p in tiers:
        if not p:
            continue
        e, v, c, u = p
        last = last or (e, c, u)
        if not _sec_current(e):
            continue
        fx = 1.0 if u == "USD" else _usd_per_unit(u)
        if not fx:
            continue
        return v * fx, e, (c if ns == "us-gaap" else f"ifrs-full:{c}"), u, fx
    return (None, last[0], last[1], last[2], None) if last else (None, None, None, None, None)
_SEC_PREDECESSORS = None


def _sec_predecessor_cik(ticker, cik):
    """Reviewed predecessor CIK for a ticker whose current filer has no annual report yet, from
    data/reference/sec_predecessor_ciks.csv; only when the current CIK is the one the entry was reviewed for. v3.1."""
    global _SEC_PREDECESSORS
    if _SEC_PREDECESSORS is None:
        import csv as _csv
        from pathlib import Path as _P
        _SEC_PREDECESSORS = {}
        _f = _P(__file__).resolve().parent / "data" / "reference" / "sec_predecessor_ciks.csv"
        if _f.exists():
            with open(_f, newline="") as _h:
                for _r in _csv.DictReader(_h):
                    try:
                        _SEC_PREDECESSORS[_r["ticker"].strip().upper()] = (int(_r["current_cik"]), int(_r["predecessor_cik"]))
                    except (KeyError, ValueError):
                        continue
    e = _SEC_PREDECESSORS.get(str(ticker or "").upper())
    try:
        return e[1] if e and int(cik) == e[0] else None
    except (TypeError, ValueError):
        return None



def _sec_filing_revenue(cik, subm, sic="", after=None):
    """v3.2 2026-12-20: (revenue in USD, end, concept, currency, USD per unit) from the latest annual report's own XBRL
    instance when its report date is later than `after` (the companyfacts pick), else None. companyfacts holds no 2026
    foreign annual report (FINDING-sec-companyfacts-holds-no-2026-annual-report-for-any-foreign-filer.md)."""
    import json as _json
    import urllib.request as _ur
    import xml.etree.ElementTree as _ET
    r = ((subm or {}).get("filings") or {}).get("recent") or {}
    forms = r.get("form") or []
    i = next((k for k, f in enumerate(forms) if f in ("10-K", "20-F", "40-F", "10-K/A", "20-F/A", "40-F/A")), None)
    if i is None:
        return None
    rd = (r.get("reportDate") or [None] * len(forms))[i]
    if not rd or (after and rd <= after):
        return None
    acc, filed, form = r["accessionNumber"][i], r["filingDate"][i], forms[i]
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
    hdr = globals().get("SEC_HEADERS") or {}
    get = lambda u: _ur.urlopen(_ur.Request(u, headers=hdr), timeout=120).read()
    try:
        items = [x["name"] for x in _json.loads(get(base + "/index.json"))["directory"]["item"]]
        inst = [n for n in items if n.endswith("_htm.xml")] or \
               [n for n in items if n.endswith(".xml") and "FilingSummary" not in n
                and not (n.startswith("R") and n[1:-4].isdigit()) and not n.endswith(("_cal.xml", "_def.xml", "_lab.xml", "_pre.xml"))]
        if not inst:
            return None
        root = _ET.fromstring(get(f"{base}/{inst[0]}"))
    except Exception:
        return None
    ctx, units = {}, {}
    for el in root:
        tag = el.tag.split("}")[-1]
        if tag == "context":
            st = en = None
            dim = False
            for x in el.iter():
                t = x.tag.split("}")[-1]
                if t == "startDate":
                    st = (x.text or "").strip()
                elif t == "endDate":
                    en = (x.text or "").strip()
                elif t in ("explicitMember", "typedMember"):
                    dim = True
            if st and en and not dim:
                ctx[el.get("id")] = (st, en)
        elif tag == "unit":
            ms = [(x.text or "").strip() for x in el.iter() if x.tag.split("}")[-1] == "measure"]
            if len(ms) == 1 and ms[0].lower().startswith("iso4217:"):
                units[el.get("id")] = ms[0].split(":", 1)[1].upper()
    facts = {}
    for el in root:
        if "}" not in el.tag:
            continue
        uri, name = el.tag[1:].split("}", 1)
        ns = "ifrs-full" if "ifrs" in uri else "us-gaap" if "us-gaap" in uri else None
        c, u = ctx.get(el.get("contextRef")), units.get(el.get("unitRef"))
        if not ns or not c or not u:
            continue
        try:
            v = float((el.text or "").strip())
        except ValueError:
            continue
        facts.setdefault(ns, {}).setdefault(name, {"units": {}})["units"].setdefault(u, []).append(
            {"val": v, "start": c[0], "end": c[1], "form": form, "filed": filed})
    p = sec_revenue_v3(facts, sic)
    if not p or not p[0] or (after and p[1] <= after):
        return None
    return p[0], p[1], f"{p[2]} ({form} filed {filed})", p[3], p[4]


_SEC_RD_CONCEPTS = ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost")


def sec_research_expense(facts, end=None, currency="USD", fx=1.0):
    """(R&D in USD, period end): the fiscal year ending `end` (the revenue's) when filed, else the latest one. 2026-12-22.
    Before, it was the oldest year of the latest 10-K, the same `fy` mistake SEC revenue v2 fixed."""
    g = (facts or {}).get("us-gaap") or {}
    latest = None
    for c in _SEC_RD_CONCEPTS:
        by_end = _sec_annual(((g.get(c) or {}).get("units") or {}).get(currency or "USD"))
        if end and by_end.get(end):
            return by_end[end] * (fx or 1.0), end
        if by_end and (latest is None or max(by_end) > latest[1]):
            latest = (by_end[max(by_end)] * (fx or 1.0), max(by_end))
    return latest or (None, None)


# ── SEC revenue v3 END ────────────────────────────────────────────────────────────────


def fetch_sec(company_name, ticker):
    """Fetch SEC EDGAR data: 10-K headcount, revenue, R&D, filings."""
    if not ticker:
        return None
    
    result = {"company": company_name, "ticker": ticker}
    
    
    
    # Get company facts (structured data)
    try:
        # v1.8.1: one cached copy of SEC's ticker file for the whole run
        # (sec_index.py), not a fresh ~800 KB download per company. Dot/hyphen
        # share classes (BRK.B vs BRK-B) are handled there, as is a symbol SEC
        # has dropped from its directory but whose CIK we already resolved.
        # The company name follows SEC's title, so a filer that renames is
        # published under the name it files under.
        import sec_index
        cik = sec_index.get_cik(ticker)
        if cik:
            _sec_title = sec_index.get_title(ticker)
            if _sec_title:
                result["company"] = _sec_title
        
        if cik:
            facts = safe_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=SEC_HEADERS)
            if facts:
                us_gaap = facts.get("facts", {}).get("us-gaap", {})
                
                # Revenue
                # SEC revenue v2 2026-12-15: the latest fiscal-year period, not the oldest year of the latest 10-K.
                # The submissions file is fetched here for the SIC (banks) and reused for the filing count below.
                _subm = safe_get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=SEC_HEADERS)
                _rv, _rend, _rconcept, _rccy, _rfx = sec_revenue_v3(facts.get("facts", {}), (_subm or {}).get("sic", ""))  # v3
                if not _rv:   # v3.1: a reorganised filer's last annual report can sit under its predecessor's CIK (reviewed list)
                    _pred = _sec_predecessor_cik(ticker, cik)
                    if _pred:
                        _pf = safe_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(_pred):010d}.json", headers=SEC_HEADERS)
                        if _pf:
                            _rv, _rend, _rconcept, _rccy, _rfx = sec_revenue_v3(_pf.get("facts", {}), (_subm or {}).get("sic", ""))
                            if _rv:
                                _rconcept = f"{_rconcept} (predecessor CIK {int(_pred)})"
                # v3.2 2026-12-20: an annual report newer than companyfacts holds is read from the filing's own XBRL instance
                _rf = _sec_filing_revenue(cik, _subm, (_subm or {}).get("sic", ""), after=_rend if _rv else None)
                if _rf:
                    _rv, _rend, _rconcept, _rccy, _rfx = _rf
                if _rv:
                    result["revenue"] = _rv
                    result["revenue_period_end"] = _rend
                    result["revenue_concept"] = _rconcept
                    result["revenue_currency"] = _rccy
                    result["fx_to_usd"] = _rfx
                
                # Headcount (NumberOfEmployees)
                emp_data = us_gaap.get("EntityNumberOfEmployees", us_gaap.get("NumberOfEmployees", {}))
                if not emp_data:
                    # Try dei namespace
                    emp_data = facts.get("facts", {}).get("dei", {}).get("EntityNumberOfEmployees", {})
                emp_units = emp_data.get("units", {}).get("pure", emp_data.get("units", {}).get("employee", []))
                annual_emp = [e for e in emp_units if e.get("form") == "10-K" and e.get("fy", 0) >= 2021]
                if annual_emp:
                    sorted_emp = sorted(annual_emp, key=lambda x: x.get("fy", 0), reverse=True)
                    result["headcount"] = {"value": sorted_emp[0].get("val", 0)}
                    if len(sorted_emp) >= 2:
                        prev = float(sorted_emp[1].get("val", 0) or 0)
                        curr = float(sorted_emp[0].get("val", 0) or 0)
                        if prev > 0:
                            result["headcount_change_pct"] = round((curr - prev) / prev * 100, 1)
                
                # R&D
                _rdv, _rdend = sec_research_expense(facts.get("facts", {}), result.get("revenue_period_end"),
                                                    result.get("revenue_currency"), result.get("fx_to_usd"))
                if _rdv and _sec_current(_rdend):
                    result["rd_expense"] = _rdv
                    result["rd_period_end"] = _rdend
                
                # Compute derived signals
                rev = float(result.get("revenue", 0) or 0)
                hc = float(result.get("headcount", {}).get("value", 0) if isinstance(result.get("headcount"), dict) else result.get("headcount", 0) or 0)
                rd = float(result.get("rd_expense", 0) or 0)
                
                if hc > 0 and rev > 0:
                    result["revenue_per_employee"] = round(rev / hc)
                if hc > 0 and rd > 0:
                    result["rd_per_employee"] = round(rd / hc)
                    if rev > 0:
                        result["displacement_signal"] = round((rd / rev * 100) - (hc / (rev / 200000)) * 5, 1)
                
                # Filing count
                filings = _subm if _subm is not None else safe_get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=SEC_HEADERS)
                if filings:
                    recent = filings.get("filings", {}).get("recent", {})
                    forms = recent.get("form", [])
                    dates = recent.get("filingDate", [])
                    cutoff = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
                    recent_count = sum(1 for d in dates if d >= cutoff)
                    result["total_recent_filings"] = recent_count
                    result["category"] = filings.get("category", "")
                    result["sic"] = filings.get("sic", "")
                    result["sic_description"] = filings.get("sicDescription", "")
    except Exception as e:
        pass
    
    if len(result) <= 2:
        return None
    
    # Structure for scoring engine
    return {
        "company": company_name, "ticker": ticker,
        "h_signals": {
            "revenue_per_employee": result.get("revenue_per_employee"),
            "headcount": result.get("headcount"),
            "headcount_change_pct": result.get("headcount_change_pct"),
            "displacement_signal": result.get("displacement_signal"),
            "rd_per_employee": result.get("rd_per_employee"),
        },
        "m_signals": {
            "litigation": {"value": 0},
            "rd_expense": result.get("rd_expense", 0),
            "rd_period_end": result.get("rd_period_end"),
            "revenue": result.get("revenue", 0),  # Stored so downstream merge can compute RPE
            "revenue_source": "SEC" if result.get("revenue") else None,  # SEC revenue v2
            "revenue_period_end": result.get("revenue_period_end"),
            "revenue_concept": result.get("revenue_concept"),
            "revenue_currency": result.get("revenue_currency"),
            "fx_to_usd": result.get("fx_to_usd"),
        },
        "n_signals": {
            "total_recent_filings": result.get("total_recent_filings", 0),
            "category": result.get("category", ""),
            "sic": result.get("sic", ""),
            "sic_description": result.get("sic_description", ""),
        },
        "u_signals": {},
        "a_signals": {},
    }


# ═══════════════════════════════════════════════════════════════════════
# SOURCE 2: EPA ECHO (free, no key)
# ═══════════════════════════════════════════════════════════════════════

def fetch_epa(company_name, ticker):
    """Fetch EPA ECHO data: violations, penalties, inspections."""
    clean_name = company_name.split(",")[0].split("(")[0].strip()
    data = safe_get("https://echodata.epa.gov/echo/dfr_rest_services.get_facility_info",
                    params={"p_fn": clean_name, "output": "JSON"})
    if not data:
        return None
    
    facilities = data.get("Results", {}).get("FacilityInfo", [])
    if not facilities:
        return None
    
    total_violations = 0
    total_penalties = 0
    total_inspections = 0
    
    for f in facilities[:5]:  # Top 5 facilities
        total_violations += int(f.get("CurrVioStatus", "0") or "0") if f.get("CurrVioStatus", "").isdigit() else (1 if f.get("CurrVioStatus") == "Y" else 0)
        total_inspections += int(f.get("InspCount", "0") or "0")
    
    return {
        "company": company_name, "ticker": ticker,
        "a_signals": {
            "total_violations_3yr": total_violations,
            "total_inspections": total_inspections,
            "facility_count": len(facilities),
        },
        "m_signals": {
            "total_penalties": total_penalties,
            "formal_actions": total_violations,
        },
    }


# ═══════════════════════════════════════════════════════════════════════
# SOURCE 3: BLS (free, no key for public data)
# ═══════════════════════════════════════════════════════════════════════

# fetch_bls_benchmarks() was removed in v1.7.0. It made no API call -- it returned eight
# hand-typed figures (Technology 120000, Retail 35000, ...) and wrote them to
# data/bls/industry_benchmarks.json, where the directory name and the log line "BLS: 8 industry
# benchmarks saved" made them read as Bureau of Labor Statistics data. Nothing downstream could
# use them anyway: scoring_engine reads bls_data["industries"][slug]["wage_vs_national"], and that
# file had no "industries" key, used title-case names instead of the engine's lowercase slugs, and
# carried avg_wage / employment_growth rather than wage_vs_national.
#
# bls_pipeline.py is the real fetcher and already writes the {"industries": {...}} shape. Grounding
# H.2 needs three things: wire bls_pipeline.py into run_all.py, have it emit wage_vs_national
# (industry average hourly earnings over the national average), and key it by the same slugs
# get_industry() returns.


# ═══════════════════════════════════════════════════════════════════════
# SOURCE 4-5: Finnhub (ESG + News + Glassdoor proxy)
# ═══════════════════════════════════════════════════════════════════════

def fetch_finnhub(ticker, finnhub_key):
    """Fetch Finnhub ESG scores. Returns (esg, None).
    
    Note: Previously returned a fake Glassdoor proxy with hardcoded 3.5/3.3/70
    ratings, which was a stub that was never completed. The scoring engine
    already detects this proxy signature and clears it (score_u_dimension
    lines 355-359), so removing it here is a no-op on actual scores but:
      1. Saves Finnhub API quota (free tier = 60 calls/min + daily cap)
      2. Eliminates misleading fake data in raw SEC records
      3. Makes the U dimension's fallback to CFPB/DEI/industry defaults
         explicit instead of going through a scoring-engine workaround
    
    Circuit breaker: once a 429 is observed, subsequent calls short-circuit
    to (None, None) without attempting the network call. This prevents the
    collection from wasting hours retrying an exhausted daily quota.
    
    Real Glassdoor replacement (paid Finnhub tier, Comparably, Indeed scraping,
    or equivalent) is a post-launch v1.1 task.
    """
    global _FINNHUB_EXHAUSTED
    if _FINNHUB_EXHAUSTED:
        return None, None
    if not finnhub_key or not ticker:
        return None, None
    
    # ESG scores — real data, keep
    esg = safe_get(f"https://finnhub.io/api/v1/stock/esg", params={"symbol": ticker, "token": finnhub_key})
    
    # If the ESG call returned None AND we haven't already tripped the breaker,
    # it might be a rate-limit. Verify with a cheap HEAD check before tripping.
    if esg is None:
        try:
            import requests
            r = requests.head(f"https://finnhub.io/api/v1/stock/esg",
                              params={"symbol": ticker, "token": finnhub_key}, timeout=5)
            if r.status_code == 429:
                _FINNHUB_EXHAUSTED = True
                print(f"    ⚠ Finnhub daily quota exhausted — skipping for rest of run")
        except Exception:
            pass
    
    return esg, None


# ═══════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════
# SOURCE 6-8: Yahoo/FMP/Alpha Vantage (financial data)
# ═══════════════════════════════════════════════════════════════════════

def fetch_fmp(ticker, fmp_key):
    """Fetch FMP financial data.
    
    Note: FMP deprecated /api/v3/profile/{ticker} in August 2025.
    Now uses /stable/profile?symbol={ticker} which returns the same fields.
    """
    if not fmp_key or not ticker:
        return None
    data = safe_get(f"https://financialmodelingprep.com/stable/profile",
                    params={"symbol": ticker, "apikey": fmp_key})
    if data and isinstance(data, list) and len(data) > 0:
        p = data[0]
        return {
            "market_cap": p.get("marketCap", 0),
            "employees": p.get("fullTimeEmployees", 0),
            "industry": p.get("industry", ""),
            "sector": p.get("sector", ""),
            "price": p.get("price", 0),
        }
    return None


_FX_USD = {}


def _usd_per_unit(ccy):
    """USD per one unit of `ccy`, from yfinance's latest {CCY}USD=X quote, cached per run.

    Returns None when no finite positive rate is available. The caller then treats revenue as
    missing, because a missing number is better than a number in the wrong currency.
    """
    ccy = (ccy or "").strip().upper()
    if ccy == "USD":
        return 1.0
    if ccy in _FX_USD:
        return _FX_USD[ccy]
    rate = None
    try:
        import math
        import yfinance as yf
        q = yf.Ticker(f"{ccy}USD=X")
        for getter in (lambda: q.fast_info["last_price"], lambda: (q.info or {}).get("regularMarketPrice")):
            try:
                v = float(getter())
            except Exception:
                continue
            if math.isfinite(v) and v > 0:
                rate = v
                break
    except Exception:
        rate = None
    _FX_USD[ccy] = rate
    return rate


def fetch_yfinance(ticker):
    """Fetch headcount + revenue from Yahoo Finance via yfinance library.
    
    Free, no API key, no rate limits as aggressive as FMP. Reliably returns
    fullTimeEmployees and totalRevenue for the vast majority of US listed
    companies. This is the primary fallback when SEC XBRL doesn't have
    employee data (which is most companies — SEC tagging is voluntary).
    """
    if not ticker:
        return None
    try:
        import yfinance as yf
    except ImportError:
        # yfinance not installed; caller will fall back to other sources
        return None
    
    try:
        t = yf.Ticker(ticker)
        info = t.info or {}
        employees = info.get("fullTimeEmployees")
        revenue = info.get("totalRevenue")
        # 2026-11-27: totalRevenue is in financialCurrency, not USD. Foreign filers reach this
        # fallback because SEC's path reads us-gaap USD only, and 32 of them were publishing yen,
        # Taiwan dollars, yuan or rupees per employee as dollars. Convert, or leave it missing.
        revenue_currency = (info.get("financialCurrency") or "USD").strip().upper()
        fx_to_usd = None
        if revenue and revenue_currency != "USD":
            fx_to_usd = _usd_per_unit(revenue_currency)
            revenue = revenue * fx_to_usd if fx_to_usd else None
        
        # Only return a result if we have at least one useful field
        if employees or revenue:
            return {
                "employees": employees if employees else None,
                "revenue": revenue if revenue else None,
                "revenue_currency": revenue_currency,
                "fx_to_usd": fx_to_usd,
                "sector": info.get("sector", ""),
                "industry": info.get("industry", ""),
            }
    except Exception:
        # yfinance can throw various errors (network, parsing, ticker not found)
        # Silently return None and let caller try other sources
        pass
    return None


# ═══════════════════════════════════════════════════════════════════════
# SOURCE 9-10: CDP + DEI/HRC (public indices)
# ═══════════════════════════════════════════════════════════════════════

# CDP and DEI/HRC are published as annual reports — we maintain curated data
# These are loaded from existing data files if available

def load_cdp_data():
    """Load CDP climate scores from curated data."""
    cdp_file = DATA_DIR / "cdp" / "all_companies.json"
    if cdp_file.exists():
        return json.load(open(cdp_file))
    return []

def load_dei_hrc_data():
    """Load DEI/HRC inclusion indices from curated data."""
    dei_file = DATA_DIR / "dei" / "all_companies.json"
    hrc_file = DATA_DIR / "hrc" / "all_companies.json"
    dei = json.load(open(dei_file)) if dei_file.exists() else []
    hrc = json.load(open(hrc_file)) if hrc_file.exists() else []
    return dei, hrc


# ═══════════════════════════════════════════════════════════════════════
# SOURCE 11-14: NewsAPI + Layoffs + WARN + CEO signals
# ═══════════════════════════════════════════════════════════════════════

def fetch_news(company_name, newsapi_key):
    """Fetch recent news for decay detection."""
    if not newsapi_key:
        return []
    data = safe_get("https://newsapi.org/v2/everything",
                    params={"q": f'"{company_name}" AND (layoff OR AI OR ethics OR scandal)',
                            "sortBy": "publishedAt", "pageSize": 5, "apiKey": newsapi_key,
                            "from": (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")})
    if data:
        return data.get("articles", [])
    return []


def fetch_layoffs(company_name):
    """Check layoffs.fyi data (scraped, cached)."""
    # Layoffs.fyi doesn't have a public API — we use cached CSV
    layoffs_file = DATA_DIR / "layoffs" / "layoffs_data.json"
    if layoffs_file.exists():
        data = json.load(open(layoffs_file))
        for entry in data:
            if company_name.lower() in entry.get("company", "").lower():
                return entry
    return None


# ═══════════════════════════════════════════════════════════════════════
# SOURCES 15-26: Subsignal + Extended (already built)
# ═══════════════════════════════════════════════════════════════════════

def fetch_subsignals(company_name, ticker, domain=None, industry=None):
    """Delegate to subsignal_pipelines.py"""
    try:
        from subsignal_pipelines import fetch_all_subsignals
        return fetch_all_subsignals(company_name, ticker, domain, industry)
    except ImportError:
        return {}

def fetch_extended(company_name, ticker, domain=None, industry=None):
    """Delegate to extended_pipelines.py"""
    try:
        from extended_pipelines import fetch_all_extended
        return fetch_all_extended(company_name, ticker, domain, industry)
    except ImportError:
        return {}


# ═══════════════════════════════════════════════════════════════════════
# MASTER COLLECTOR
# ═══════════════════════════════════════════════════════════════════════

def safe_filename(name, ticker):
    """Sanitize a company name/ticker for use as a filename."""
    raw = ticker or name.replace(' ', '_')
    return raw.replace('/','_').replace('\\','_').replace(':','_').replace('*','_').replace('?','_').replace('"','_').replace('<','_').replace('>','_').replace('|','_').upper()


def is_stale(filepath, max_age_hours=24):
    """Check if a file is older than max_age_hours."""
    if not filepath.exists():
        return True
    age = time.time() - filepath.stat().st_mtime
    return age > (max_age_hours * 3600)


# HI-PATCH:keep-old-values:v1
# A re-collection must never replace real data with a blank. Yahoo throttles,
# FMP runs out of calls, an endpoint times out: the fresh record then comes
# back with None where last run had a value. Without this, one bad night
# would wipe good data and the score would slide to neutral defaults.
# Zeros count as blank only for SEC fields whose 0 means "not fetched"
# (fetch_sec defaults them to 0); a real 0 like an EPA violation count stands.
_ZERO_MEANS_MISSING = {"revenue", "rd_expense", "total_recent_filings"}
_KEPT = []  # one entry per preserved value; list.append is thread-safe


def _blank(key, v):
    if v is None or v == "" or v == [] or v == {}:
        return True
    return key in _ZERO_MEANS_MISSING and v == 0


def fill_missing(new, old):
    """Fill blanks in `new` from `old`, recursively. Returns `new`."""
    if not isinstance(new, dict) or not isinstance(old, dict):
        return new
    for k, ov in old.items():
        if _blank(k, ov):
            continue
        if k not in new or _blank(k, new[k]):
            new[k] = ov
            _KEPT.append(k)
        elif isinstance(new[k], dict) and isinstance(ov, dict):
            # HI-PATCH:declared-absence:v1 — a record that says it looked and found nothing
            # is not a gap to be filled. Without this, a scorer that correctly returns None
            # has its verdict overwritten by the previous night's value, every night. That
            # is what happened to PR #77's FDA fix on 2026-11-14: it ran, and all 1,050
            # zero-recall records still scored 85 the next morning.
            # Only records carrying "absent" are affected; raw=None still means outage and
            # still keeps the old value, which is what this guard exists for.
            if new[k].get("absent"):
                continue
            fill_missing(new[k], ov)
    return new


def _read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _to_num(v):  # HI-PATCH:headcount-typeerror:v1
    """Coerce headcount/revenue to a number. FMP returns employees as a string."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, dict):
        v = v.get("value")
        if v is None:
            return None
    if isinstance(v, (int, float)):
        return v if v else None
    if isinstance(v, str):
        t = v.strip().replace(",", "").replace("$", "")
        try:
            f = float(t)
        except ValueError:
            return None
        return f if f else None
    return None


def collect_one(company, keys, core, subsignals, extended, data_dir, incremental_hours=0):
    """Collect all data for a single company. Thread-safe."""
    name = company["name"]
    ticker = company.get("ticker", "")
    industry = company.get("industry", "")
    domain = company.get("domains", [""])[0] if company.get("domains") else ""
    
    if not name and not ticker:
        return None
    
    safe = safe_filename(name, ticker)

    # HI-PATCH:collect-budget:v1 — out of time: leave this company for tomorrow
    if _DEADLINE and time.time() > _DEADLINE:
        return {"skipped": True, "budget": True, "name": name, "ticker": ticker}
    
    # Incremental: skip if data is fresh
    if incremental_hours > 0:
        ss_file = data_dir / "subsignals" / f"{safe}.json"
        ext_file = data_dir / "extended" / f"{safe}.json"
        if not is_stale(ss_file, incremental_hours) and not is_stale(ext_file, incremental_hours):
            return {"skipped": True, "name": name, "ticker": ticker}
    
    result = {"name": name, "ticker": ticker, "sec": None, "epa": None, "glassdoor": None}
    
    finnhub_key = keys.get("finnhub")
    fmp_key = keys.get("fmp")
    
    if core:
        sec = fetch_sec(name, ticker)
        if sec:
            result["sec"] = sec
        
        epa = fetch_epa(name, ticker)
        if epa:
            result["epa"] = epa
        
        if finnhub_key and ticker:
            esg, gd = fetch_finnhub(ticker, finnhub_key)
            if gd:
                result["glassdoor"] = gd
        
        # ─── HEADCOUNT + REVENUE FALLBACK CHAIN ───────────────────────────
        # SEC XBRL rarely has tagged employee counts (voluntary disclosure).
        # Chain: SEC primary → Yahoo Finance (free) → FMP (paid) → leave None
        # We try to populate BOTH headcount and revenue from whichever source
        # provides them, then compute revenue_per_employee at the end.
        if result.get("sec"):
            sec_data = result["sec"]
            h_sigs = sec_data.setdefault("h_signals", {})
            m_sigs = sec_data.setdefault("m_signals", {})
            
            # Extract current state from SEC fetch
            current_hc = h_sigs.get("headcount")
            if isinstance(current_hc, dict):
                current_hc = current_hc.get("value")
            current_rev = m_sigs.get("revenue", 0)
            
            need_hc = not current_hc
            need_rev = not current_rev
            
            # Fallback 1: Yahoo Finance (free, no key)
            if need_hc or need_rev:
                yf_data = fetch_yfinance(ticker)
                if yf_data:
                    if need_hc and yf_data.get("employees"):
                        h_sigs["headcount"] = {"value": yf_data["employees"]}
                        current_hc = yf_data["employees"]
                        need_hc = False
                    if need_rev and yf_data.get("revenue"):
                        m_sigs["revenue"] = yf_data["revenue"]
                        m_sigs["revenue_source"] = "Yahoo fallback"  # SEC revenue v2: not a confirmation
                        current_rev = yf_data["revenue"]
                        need_rev = False
            
            # Fallback 2: FMP (paid, requires key)
            if (need_hc or need_rev) and fmp_key and ticker:
                fmp = fetch_fmp(ticker, fmp_key)
                if fmp:
                    if need_hc and fmp.get("employees"):
                        h_sigs["headcount"] = {"value": fmp["employees"]}
                        current_hc = fmp["employees"]
                        need_hc = False
                    # FMP profile doesn't include revenue; that field stays missing
            
            # Compute revenue_per_employee from whatever we have
            # HI-PATCH:headcount-typeerror:v1
            _hc, _rev = _to_num(current_hc), _to_num(current_rev)
            if _hc:
                h_sigs["headcount"] = {"value": int(_hc)}
            if _rev:
                m_sigs["revenue"] = _rev
            if _hc and _rev:
                h_sigs["revenue_per_employee"] = round(_rev / _hc)
        # ──────────────────────────────────────────────────────────────────
    
    if subsignals:
        ss = fetch_subsignals(name, ticker, domain, industry)
        if ss:
            ss_dir = data_dir / "subsignals"
            ss_dir.mkdir(parents=True, exist_ok=True)
            ss_file = ss_dir / f"{safe}.json"
            fill_missing(ss, _read_json(ss_file))  # HI-PATCH:keep-old-values:v1
            with open(ss_file, "w") as f:
                json.dump(ss, f, indent=2)
            result["subsignals"] = sum(1 for v in ss.values() if v)
    
    if extended:
        ext = fetch_extended(name, ticker, domain, industry)
        if ext:
            ext_dir = data_dir / "extended"
            ext_dir.mkdir(parents=True, exist_ok=True)
            ext_file = ext_dir / f"{safe}.json"
            payload = {ticker.upper(): ext} if ticker else {name: ext}
            fill_missing(payload, _read_json(ext_file))  # HI-PATCH:keep-old-values:v1
            with open(ext_file, "w") as f:
                json.dump(payload, f, indent=2)
            result["extended"] = sum(1 for v in ext.values() if v)
    
    return result


_DEADLINE = 0.0  # HI-PATCH:collect-budget:v1


def _data_age_key(company):
    """Sort key: companies whose gate files are oldest (or missing) come first."""
    safe = safe_filename(company.get("name", ""), company.get("ticker", ""))
    ts = []
    for sub in ("subsignals", "extended"):
        f = DATA_DIR / sub / f"{safe}.json"
        ts.append(f.stat().st_mtime if f.exists() else 0.0)
    return min(ts)


def collect_all(companies, keys, core=True, subsignals=True, extended=True, workers=8, incremental_hours=0):
    """Collect data from all 34 sources for all companies. Parallel + incremental."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    global _DEADLINE

    # HI-PATCH:collect-budget:v1
    # HI_COLLECT_BUDGET_MIN caps collection time so the job can't hit its
    # timeout and lose the whole night. Oldest data goes first, so whatever
    # doesn't fit tonight is first in line tomorrow.
    budget_min = float(os.environ.get("HI_COLLECT_BUDGET_MIN", "0") or 0)
    _DEADLINE = time.time() + budget_min * 60 if budget_min > 0 else 0.0
    companies = sorted(companies, key=_data_age_key)
    budget_skipped = 0
    
    sec_results = []
    epa_results = []
    glassdoor_results = []
    cdp_results = load_cdp_data()
    
    total = len(companies)
    skipped = 0
    completed = 0
    
    print(f"\n  Workers: {workers} threads | Incremental: {'ON (' + str(incremental_hours) + 'h)' if incremental_hours else 'OFF (full refresh)'}")
    
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {}
        for i, company in enumerate(companies):
            future = executor.submit(
                collect_one, company, keys, core, subsignals, extended, 
                DATA_DIR, incremental_hours
            )
            futures[future] = (i, company)
        
        for future in as_completed(futures):
            i, company = futures[future]
            try:
                result = future.result()
                if result is None:
                    continue
                
                if result.get("budget"):
                    budget_skipped += 1
                    continue
                if result.get("skipped"):
                    skipped += 1
                    continue
                
                completed += 1
                name = result["name"]
                ticker = result["ticker"]
                
                # Collect core results
                if result.get("sec"):
                    sec_results.append(result["sec"])
                if result.get("epa"):
                    epa_results.append(result["epa"])
                if result.get("glassdoor"):
                    glassdoor_results.append(result["glassdoor"])
                
                # Progress
                ss_count = result.get("subsignals", 0)
                ext_count = result.get("extended", 0)
                status = []
                if result.get("sec"): status.append("SEC")
                if result.get("glassdoor"): status.append("Finnhub")
                if ss_count: status.append(f"{ss_count}ss")
                if ext_count: status.append(f"{ext_count}ext")
                
                print(f"  [{completed + skipped}/{total}] {name or ticker} {'· ' + ', '.join(status) if status else ''}")
                
            except Exception as e:
                name = company.get("name", "?")
                ticker = company.get("ticker", "?")
                print(f"  [{completed + skipped}/{total}] {name} ({ticker}) ERROR: {e}")
    
    # Save all core data
    if core:
        save_dir = lambda name: (DATA_DIR / name).mkdir(parents=True, exist_ok=True) or DATA_DIR / name
        
        def _merge_save(fresh_records, source_dir, source_label):
            """Merge fresh records with existing all_companies.json by ticker.
            
            Critical for incremental runs: companies skipped due to fresh data
            (--incremental N) must NOT be removed from the combined file.
            Without this merge, incremental runs would wipe data for any
            company not freshly collected in that run.
            """
            combined_path = source_dir / "all_companies.json"
            existing = []
            if combined_path.exists():
                try:
                    with open(combined_path) as f:
                        existing = json.load(f)
                except (json.JSONDecodeError, IOError) as e:
                    print(f"  ⚠ Could not read existing {source_label} all_companies.json: {e}")
                    existing = []
            
            # Index existing by ticker for fast overlay
            by_ticker = {}
            for r in existing:
                t = r.get("ticker")
                if t:
                    by_ticker[t] = r
            
            # Overlay fresh records (these replace existing entries by ticker)
            fresh_count = 0
            for r in fresh_records:
                t = r.get("ticker")
                if t:
                    by_ticker[t] = fill_missing(r, by_ticker.get(t))  # HI-PATCH:keep-old-values:v1
                    fresh_count += 1
            
            merged = list(by_ticker.values())
            with open(combined_path, "w") as f:
                json.dump(merged, f, indent=2)
            
            preserved = len(merged) - fresh_count
            if preserved > 0:
                print(f"  {source_label}: {fresh_count} freshly collected, {preserved} preserved from previous runs, {len(merged)} total saved")
            else:
                print(f"  {source_label}: {len(merged)} companies saved")
        
        if sec_results:
            d = save_dir("sec")
            _merge_save(sec_results, d, "SEC EDGAR")
        
        if epa_results:
            d = save_dir("epa")
            _merge_save(epa_results, d, "EPA ECHO")
        
        if glassdoor_results:
            d = save_dir("glassdoor")
            _merge_save(glassdoor_results, d, "Glassdoor (via Finnhub)")
        
        # BLS: removed in v1.7.0. fetch_bls_benchmarks() returned eight hand-typed numbers and
        # wrote them to data/bls/industry_benchmarks.json, which reads as agency data to anyone
        # browsing the repo. bls_pipeline.py is the real fetcher; see its docstring for what
        # wiring it in would take.
    
    if skipped:
        print(f"\n  ⏭ Skipped {skipped} companies (data fresh within {incremental_hours}h)")
    print(f"  Collected {completed} companies this run")
    if budget_skipped:
        print(f"  ⏱ Time budget ({budget_min:g} min) reached: {budget_skipped} companies left for the next run")
    if _KEPT:
        from collections import Counter
        top = ", ".join(f"{k} {n}" for k, n in Counter(_KEPT).most_common(8))
        print(f"  Kept {len(_KEPT)} previous values where the fresh fetch came back empty ({top})")
    
    return {
        "sec": len(sec_results),
        "epa": len(epa_results),
        "glassdoor": len(glassdoor_results),
        "cdp": len(cdp_results),
        "bls": "loaded",
        "skipped": skipped,
        "collected": completed,
        "left_for_next_run": budget_skipped,
    }


# ═══════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════

def main():
    import argparse
    parser = argparse.ArgumentParser(description="HI. Data Collector — All 34 Sources")
    parser.add_argument("--all", action="store_true", help="Fetch all 34 sources")
    parser.add_argument("--core", action="store_true", help="Core 6 only")
    parser.add_argument("--subsignals", action="store_true", help="6 subsignal sources")
    parser.add_argument("--extended", action="store_true", help="12 extended sources")
    parser.add_argument("--company", help="Single company name")
    parser.add_argument("--data", default="data", help="Data directory")
    parser.add_argument("--workers", type=int, default=8, help="Parallel threads (default: 8)")
    parser.add_argument("--incremental", type=int, default=0, help="Skip companies with data fresher than N hours (0=full refresh)")
    args = parser.parse_args()
    
    global DATA_DIR
    DATA_DIR = Path(args.data)
    
    # Default to --all if nothing specified
    if not any([args.all, args.core, args.subsignals, args.extended]):
        args.all = True
    
    print("╔══════════════════════════════════════════════════════════╗")
    print("║  HI. Data Collector — 34 Free Public Sources           ║")
    print("╚══════════════════════════════════════════════════════════╝")
    
    # Load API keys
    keys = {
        "finnhub": load_key("finnhub"),
        "fmp": load_key("fmp"),
        "fred": load_key("fred"),
        "newsapi": load_key("newsapi"),
    }
    
    found_keys = [k for k, v in keys.items() if v]
    missing_keys = [k for k, v in keys.items() if not v]
    print(f"\n  API keys found: {', '.join(found_keys) or 'none'}")
    if missing_keys:
        print(f"  API keys missing: {', '.join(missing_keys)} (some sources will be skipped)")
    
    # Load companies
    companies = load_company_list()
    if args.company:
        companies = [{"name": args.company, "ticker": "", "industry": "", "domains": []}]
    
    if not companies:
        print("\n  No companies to collect. Run scoring engine first or use --company.")
        return
    
    print(f"\n  Collecting data for {len(companies)} companies...")
    start = time.time()
    
    results = collect_all(
        companies, keys,
        core=args.all or args.core,
        subsignals=args.all or args.subsignals,
        extended=args.all or args.extended,
        workers=args.workers,
        incremental_hours=args.incremental,
    )
    
    elapsed = round(time.time() - start, 1)
    print(f"\n{'═' * 60}")
    print(f"  ✓ Data collection complete in {elapsed}s")
    print(f"  Next: python3 run_all.py")
    print(f"{'═' * 60}")


if __name__ == "__main__":
    main()
