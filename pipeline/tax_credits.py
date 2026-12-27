#!/usr/bin/env python3
"""Tax credits each company says lowered its income tax, from its own annual report (SEC XBRL frames). Shown, NOT scored (2026-12-27):
the Taxes paid signal (M.3) already falls when credits lower a tax bill, so scoring them would count the same thing twice.

    python3 tax_credits.py [--cache FOLDER]        # writes data/gov/tax_credits.json

Four lines of the tax reconciliation are used, latest year, positive amounts only: research, investment, energy, other. Not used:
  foreign tax credits   they stop a company being taxed twice on the same income
  the "tax credits" total   by its definition it can include foreign tax credits
  deferred taxes        taxes put off, not credits
  foreign annual reports (20-F, 40-F), whose credits follow other countries' rules
A company that reports none of the four lines says nothing about credits. It never says $0. Read once a week; if SEC does not
answer or the file comes back much smaller, the last dated figures are kept.
"""
import argparse
import ast
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import sec_index

HERE = Path(__file__).resolve().parent
REFRESH_DAYS, SMALLEST, LARGEST = 7, 1_000_000, 10_000_000_000
TAGS = {"research": "IncomeTaxReconciliationTaxCreditsResearch", "investment": "IncomeTaxReconciliationTaxCreditsInvestment",
        "energy": "EffectiveIncomeTaxRateReconciliationTaxCreditEnergyRelatedAmount", "other": "IncomeTaxReconciliationTaxCreditsOther"}


def frame(tag, y, hdr, cache):
    f = cache / f"{tag}_CY{y}.json" if cache else None
    if f:
        return json.loads(f.read_text()).get("data") or [] if f.exists() else []
    for i in range(4):
        try:
            d = json.loads(urlopen(Request(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{y}.json", headers=hdr), timeout=120).read())
            time.sleep(0.15)
            return d["data"]
        except HTTPError as e:
            if e.code == 404:
                return []
            time.sleep(4 * (i + 1))
        except Exception:
            time.sleep(4 * (i + 1))
    raise RuntimeError(f"SEC did not answer for {tag} {y}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache")
    args = ap.parse_args()
    target, today = HERE / "data" / "gov" / "tax_credits.json", date.today()
    old = json.load(open(target)) if target.exists() else {}
    if not args.cache and old and old["meta"]["read"] > str(today - timedelta(days=REFRESH_DAYS)):
        print(f"Tax credits: read {old['meta']['read']}, kept")
        return 0
    hdr = ast.literal_eval(re.search(r"^SEC_HEADERS\s*=\s*(\{.*?\})", (HERE / "data_collector.py").read_text(), re.M | re.S).group(1))
    recs = json.load(open(HERE / "data" / "sec" / "all_companies.json"))
    recs = recs.get("companies", []) if isinstance(recs, dict) else recs
    tenk = json.load(open(HERE / "data" / "gov" / "worker_facts.json"))["companies"]      # US annual reports (10-K) only
    by = {}
    for r in recs:
        if not (isinstance(r, dict) and str(r.get("ticker")).upper() in tenk and tenk[str(r["ticker"]).upper()].get("url")):
            continue
        c = sec_index.get_cik(r["ticker"]) if isinstance(r, dict) and r.get("ticker") else None
        if c:
            by[int(c)] = str(r["ticker"]).upper()
    seen = {}
    try:
        for y in range(today.year - 2, today.year + 1):
            for kind, tag in TAGS.items():
                for x in frame(tag, y, hdr, Path(args.cache).expanduser() if args.cache else None):
                    if int(x["cik"]) in by and SMALLEST <= x["val"] <= LARGEST:
                        seen.setdefault(int(x["cik"]), {}).setdefault(x["end"], {})[kind] = (round(x["val"]), x["accn"])
    except RuntimeError as e:
        print(f"   {e}; {'last figures kept' if old else 'nothing written'}")
        return 0 if old else 1
    out = {}
    for c, years in seen.items():
        end = max(years)
        if end < str(today - timedelta(days=550)):          # an old report: say nothing
            continue
        v = years[end]
        acc = max(a for _, a in v.values())
        out[by[c]] = {"end": end, "credits": {k: v[k][0] for k in TAGS if k in v}, "url": f"https://www.sec.gov/Archives/edgar/data/{c}/{acc.replace('-', '')}/"}
    if len(out) < (0.7 * old["meta"]["companies"] if old else 250):
        print(f"   only {len(out)} companies; {'last figures kept' if old else 'nothing written'}")
        return 0 if old else 1
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source": "SEC annual reports (XBRL): tax credits in the income tax reconciliation", "meta": {"read": str(today), "companies": len(out)}, "companies": dict(sorted(out.items()))}, indent=1))
    tmp.replace(target)
    print(f"Tax credits: {len(out)} companies, read {today}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
