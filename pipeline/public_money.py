#!/usr/bin/env python3
"""Federal contracts awarded to each company in the last 12 months, from USAspending.gov (US public domain). Shown, NOT scored:
decided by Aaron 2026-12-26. Contracts are payment for work, not a subsidy, and an unmatched company would escape a penalty.

    python3 public_money.py [--cache FOLDER]        # writes data/gov/public_money.json

Companies are matched by the government's recipient ID in data/gov/public_money_recipients.json, reviewed by hand, never by name.
A company that is not in that list, or not among the largest recipients, says nothing about public money. It never says $0.
Read once a week. If the record does not answer, or comes back much smaller, the last dated figures are kept.
"""
import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
URL = "https://api.usaspending.gov/api/v2/recipient/"
PAGES, REFRESH_DAYS = 8, 7


def read(cache):
    """The largest contract recipients, 1,000 a page: {(uei, level): row}"""
    out = {}
    for n in range(1, PAGES + 1):
        f = cache / f"contracts_{n}.json" if cache else None
        if f and f.exists():
            rows = json.loads(f.read_text())["results"]
        else:
            body = json.dumps({"order": "desc", "sort": "amount", "limit": 1000, "page": n, "award_type": "contracts"}).encode()
            for i in range(4):
                try:
                    rows = json.loads(urlopen(Request(URL, data=body, headers={"Content-Type": "application/json", "User-Agent": "HI Score Bot hi@thehibalance.org"}), timeout=180).read())["results"]
                    break
                except Exception as e:
                    print(f"   page {n}: {type(e).__name__} {e}")
                    time.sleep(6 * (i + 1))
            else:
                raise RuntimeError("USAspending did not answer")
            time.sleep(0.5)
        for x in rows:
            if x.get("uei"):
                out[(x["uei"], x["recipient_level"])] = x
        if len(rows) < 1000:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache")
    args = ap.parse_args()
    target, today = HERE / "data" / "gov" / "public_money.json", date.today()
    old = json.load(open(target)) if target.exists() else {}
    if not args.cache and old and old["meta"]["read"] > str(today - timedelta(days=REFRESH_DAYS)):
        print(f"Federal contracts: read {old['meta']['read']}, kept")
        return 0
    try:
        rows = read(Path(args.cache).expanduser() if args.cache else None)
    except (RuntimeError, KeyError, ValueError) as e:
        print(f"   {e}; {'last figures kept' if old else 'nothing written'}")
        return 0 if old else 1
    comp = {}
    for uei, r in json.load(open(HERE / "data" / "gov" / "public_money_recipients.json"))["recipients"].items():
        x = rows.get((uei, r["level"]))
        if x and (x["amount"] or 0) > 0:
            comp.setdefault(r["ticker"], []).append({"uei": uei, "name": x["name"], "amount": round(x["amount"]), "id": x["id"]})
    result = {}
    for t, v in sorted(comp.items()):
        v.sort(key=lambda x: -x["amount"])
        result[t] = {"contracts": sum(x["amount"] for x in v), "recipients": v, "url": f"https://www.usaspending.gov/recipient/{v[0]['id']}/latest"}
    total = sum(x["contracts"] for x in result.values())
    floor = 0.7 * old["meta"]["total"] if old else 2e11
    if len(result) < 100 or total < floor:
        print(f"   only {len(result)} companies and ${total / 1e9:.0f} billion; {'last figures kept' if old else 'nothing written'}")
        return 0 if old else 1
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source": "USAspending.gov, contracts awarded in the last 12 months", "meta": {"read": str(today), "companies": len(result), "total": total}, "companies": result}, indent=1))
    tmp.replace(target)
    print(f"Federal contracts: {len(result)} companies, ${total / 1e9:.1f} billion in the 12 months to {today}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
