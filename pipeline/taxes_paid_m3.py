#!/usr/bin/env python3
"""M.3 taxes paid: of every $100 of profit over five years, how much did the company pay in income tax? Decided by Aaron 2026-12-26.

    python3 taxes_paid_m3.py                             # nightly: writes data/gov/taxes_paid.json
    python3 taxes_paid_m3.py --out DIR                   # dry run: writes there, the repo is untouched
    python3 taxes_paid_m3.py --cache ~/.hi_cache/frames  # local run: reads SEC files saved there first

Both figures are the company's own, from its SEC filings (XBRL frames): cash paid for income taxes, and income before income
taxes. A year counts only when both exist; the latest five such years are added up, and at least three are needed.

  yardstick = the lower of its industry's median (Fama-French 30, 5 or more companies, else all) and the federal rate, $21
  M.3 = max(30, min(60, 50 + 1 point for each $1 per $100 above or below the yardstick))

Paying the full federal rate is never marked down, and an industry the law treats differently (utilities: write-offs, credits
for wind and solar) is compared with itself. Credit stops at 60 because very high rates mostly come from write-downs.

Not measured: real estate trusts and partnerships, which owe no such tax; companies with no profit over the period, or with
losses above a tenth of their profits, because past losses lawfully cut tax; companies whose outside owners hold more than a
quarter of the profit, because those owners pay part of the tax themselves; and companies without both figures (most foreign
filers). SEC's files are read again once a week; the medians are recomputed every night.
"""
import argparse
import ast
import collections as C
import json
import re
import statistics as st
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import scoring_engine as se
import sec_index

HERE = Path(__file__).resolve().parent
FEDERAL, LOW, HIGH, PER_DOLLAR = 0.21, 30, 60, 1.0
GROUP_MIN, YEARS, YEARS_MIN, LOSS_MAX, OUTSIDE_MAX, REFRESH_DAYS = 5, 5, 3, 0.10, 0.25, 7
PAID = ["IncomeTaxesPaidNet", "IncomeTaxesPaid"]
PRE = ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
       "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
       "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"]
NET, OWN, TAX = "ProfitLoss", "NetIncomeLoss", "IncomeTaxExpenseBenefit"
# Profit that belongs to outside owners, as the company states it. Not worked out as ProfitLoss minus NetIncomeLoss: SEC's
# file holds a stray NetIncomeLoss for some companies (FedEx 0), which made outside owners look like all of it.
OUTSIDE = "NetIncomeLossAttributableToNoncontrollingInterest"


def score(rate, yardstick):
    return round(max(LOW, min(HIGH, 50 + PER_DOLLAR * 100 * (rate - yardstick))), 1)


def status(r):
    """Why a company is or is not measured. r: by {year: [tax paid, profit]}, outside (share of profit), sic, company."""
    p = [b for _, b in r["by"].values()]
    if not p:
        return "no figures"
    if len(p) < YEARS_MIN:
        return "under three years"
    if str(r.get("sic")) == "6798":
        return "real estate trust"
    if re.search(r"\bL\.?P\.?$", r["company"], re.I):
        return "partnership"
    if sum(p) <= 0:
        return "no profit over the period"
    if -sum(min(0, b) for b in p) > LOSS_MAX * sum(max(0, b) for b in p):
        return "losses over a tenth of profits"
    if (r.get("outside") or 0) > OUTSIDE_MAX:
        return "outside owners hold over a quarter"
    return "measured"


def compare(rows):
    """Status, rate, yardstick and M.3 for every row. No download."""
    G, every = C.defaultdict(list), []
    seen = set()
    for t, r in sorted(rows.items()):
        for k in ("rate", "yardstick", "industry_median", "compared_with", "m3"):
            r.pop(k, None)
        r["status"] = status(r)
        r["measured"] = r["status"] == "measured"
        if r["measured"]:
            r["paid"], r["profit"] = sum(a for a, _ in r["by"].values()), sum(b for _, b in r["by"].values())
            r["rate"] = round(r["paid"] / r["profit"], 4)
            if r["cik"] not in seen:                        # GOOG and GOOGL are one company
                seen.add(r["cik"])
                G[r["group"]].append(r["rate"])
                every.append(r["rate"])
    for r in rows.values():
        if r["measured"]:
            own = r["group"] is not None and len(G[r["group"]]) >= GROUP_MIN
            r["industry_median"] = round(st.median(G[r["group"]] if own else every), 4)
            r["compared_with"] = "industry" if own else "all companies"
            r["yardstick"] = min(r["industry_median"], FEDERAL)
            r["m3"] = score(r["rate"], r["yardstick"])
    return G, every


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--cache")
    args = ap.parse_args()
    out = Path(args.out).expanduser() if args.out else HERE / "data" / "gov"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "taxes_paid.json"
    cache = Path(args.cache).expanduser() if args.cache else None
    today = date.today()
    old = {}
    for p in (target, HERE / "data" / "gov" / "taxes_paid.json"):
        if p.exists():
            old = json.load(open(p))
            break
    rows, read = old.get("companies") or {}, (old.get("meta") or {}).get("read")
    if cache or not rows or not read or read <= str(today - timedelta(days=REFRESH_DAYS)):
        try:
            rows, read = collect(today, cache, rows), str(today)
        except RuntimeError as e:
            print(f"   {e}; {'last figures kept' if rows else 'nothing to score'}")
            if not rows:
                return 1
    G, every = compare(rows)
    if len(every) < 300:
        print(f"   only {len(every)} companies measured: nothing written")
        return 1
    result = {"source": "SEC filings (XBRL): cash paid for income taxes, income before income taxes",
              "meta": {"built": str(today), "read": read, "measured": sum(r["measured"] for r in rows.values()), "federal_rate": FEDERAL,
                       "all_median": round(st.median(every), 4),
                       "rule": f"max({LOW}, min({HIGH}, 50 + {PER_DOLLAR:g} x dollars per $100 above or below min(industry median, 21)))",
                       "group_medians": {str(g): [round(st.median(v), 4), len(v)] for g, v in sorted(G.items(), key=lambda x: str(x[0]))}},
              "companies": rows}
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=1))
    tmp.replace(target)
    v = sorted(r["m3"] for r in rows.values() if r["measured"])
    q = st.quantiles(v, n=10)
    print(f"\nM.3 taxes paid: {len(v)} measured of {len(rows)}; figures read {read}")
    print(f"   {dict(C.Counter(r['status'] for r in rows.values()).most_common())}")
    print(f"   paid per $100 of profit, middle company: ${100 * st.median(every):.0f}; M.3 tenth {q[0]:.0f}, middle {st.median(v):.0f}, ninetieth {q[8]:.0f}; at {LOW}: {sum(x <= LOW for x in v)}, at {HIGH}: {sum(x >= HIGH for x in v)}")
    return 0


def collect(today, cache, kept):
    hdr = ast.literal_eval(re.search(r"^SEC_HEADERS\s*=\s*(\{.*?\})", (HERE / "data_collector.py").read_text(), re.M | re.S).group(1))
    span = range(today.year - YEARS, today.year + 1)

    def frame(tag, y):
        f = cache / f"{tag}_{y}.json" if cache else None
        if f and f.exists():
            return {int(x["cik"]): x["val"] for x in json.loads(f.read_text())["data"]}
        for i in range(4):
            try:
                body = urlopen(Request(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{y}.json", headers=hdr), timeout=120).read()
                time.sleep(0.15)                            # SEC allows 10 requests a second
                if f:
                    f.write_bytes(body)
                return {int(x["cik"]): x["val"] for x in json.loads(body)["data"]}
            except HTTPError as e:
                if e.code == 404:                           # nobody has filed this tag for this year
                    return {}
                time.sleep(4 * (i + 1))
            except Exception:
                time.sleep(4 * (i + 1))
        raise RuntimeError(f"SEC did not answer for {tag} {y}")

    val = {t: {y: frame(t, y) for y in span} for t in PAID + PRE + [NET, OWN, TAX, OUTSIDE]}
    if max(len(val[PAID[0]][y]) for y in span) < 1000 or max(len(val[TAX][y]) for y in span) < 1000:
        raise RuntimeError("SEC's files are nearly empty")
    first = lambda tags, cik, y: next((val[t][y][cik] for t in tags if cik in val[t][y]), None)
    recs = json.load(open(HERE / "data" / "sec" / "all_companies.json"))
    recs = recs.get("companies", []) if isinstance(recs, dict) else recs
    rows = {}
    for r in sorted((r for r in recs if isinstance(r, dict) and r.get("ticker")), key=lambda r: str(r["ticker"])):
        t = str(r["ticker"]).upper()
        cik = sec_index.get_cik(t)
        if not cik:
            continue
        cik, by, net, out = int(cik), {}, 0, 0
        sic = (r.get("n_signals") or {}).get("sic")
        for y in span:
            paid, pre = first(PAID, cik, y), first(PRE, cik, y)
            n = first([NET, OWN], cik, y)
            if pre is None and n is not None and cik in val[TAX][y]:
                pre = n + val[TAX][y][cik]
            if paid is not None and pre is not None:
                by[str(y)] = [paid, pre]
        by = dict(sorted(by.items())[-YEARS:])
        if by and int(max(by)) < today.year - 2:            # stopped reporting
            by = {}
        for y in map(int, by):
            if cik in val[OUTSIDE][y] and cik in val[NET][y]:
                net, out = net + val[NET][y][cik], out + val[OUTSIDE][y][cik]
        if not by and (kept.get(t) or {}).get("cik") == cik and kept[t].get("by") and int(max(kept[t]["by"])) >= today.year - 2:
            rows[t] = kept[t]
            continue
        share = out / net if net > 0 and 0 < out <= net else None
        if share is None:                                   # not stated (Blackstone splits it): use the difference only if believable every year
            v = [1 - val[OWN][y][cik] / val[NET][y][cik] for y in map(int, by) if val[NET][y].get(cik) and cik in val[OWN][y]]
            share = st.median(v) if len(v) >= YEARS_MIN and all(0.1 < x < 0.9 for x in v) else None
        rows[t] = {"company": r.get("name") or r.get("company") or t, "cik": cik, "sic": sic, "group": se.ff30_group(sic) if sic else None,
                   "by": by, "outside": round(share, 3) if share is not None else None}
    return rows


if __name__ == "__main__":
    sys.exit(main())
