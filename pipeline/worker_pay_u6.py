#!/usr/bin/env python3
"""U.6 worker pay from proxy statements (SEC Reg S-K Item 402(u); public filings). Decided by Aaron 2026-12-22.

    python3 worker_pay_u6.py                       # nightly: writes data/gov/worker_pay.json
    python3 worker_pay_u6.py --out ~/.hi_cache/wp  # dry run: writes there, the repo is untouched
    python3 worker_pay_u6.py --cache ~/.hi_cache   # local run: reuses saved filing lists and passages

Stage 1, only for a company with a new proxy statement (or a new reader version): the median employee's total pay and
the CEO's, used only when their quotient equals the ratio the company itself states (proxy_pay_reader.py).
Stage 2, every night, no download:
  reference = median of the verified companies in the Fama-French 30 group (5 or more, one per SEC filer), else of all
  U.6 = max(20, min(80, 50 + 15 x log2(median pay / reference))): 15 points per doubling, the slope H.1 uses
The CEO pay ratio is published beside it as a fact and is not scored: one stock grant can move it tenfold.

What the number does not say: SEC does not let companies annualize part-time pay, and a mostly overseas workforce lowers
the median. The industry comparison absorbs part of that, not all. Smaller reporting, emerging growth and foreign
companies are exempt; a company with no verified figure is not measured, never scored low.

Kept on the last verified record and printed as REVIEW every night: a new proxy that cannot be verified, or one that moves
the median more than 2.5x. It is not downloaded again until the reader changes. After reading one by hand, add its accession number to REVIEWED with the median and the CEO pay it states.
A proxy older than 550 days expires.
"""
import argparse
import ast
import collections as C
import json
import math
import re
import statistics as st
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

import proxy_pay_reader as reader
import scoring_engine as se
import sec_index

READER = "proxy_pay_reader v1"
HERE = Path(__file__).resolve().parent
# GROUP_MIN 8 -> 5 on 2026-12-26: seven drink companies have a figure, so Coca-Cola was compared with banks and software.
SLOPE, LOW, HIGH, GROUP_MIN = 15, 20, 80, 5
MAX_AGE_DAYS, JUMP = 550, 2.5
# Read by hand against the proxy statement, 2026-12-22: accession number -> (median pay, CEO pay). The reader found two
# medians in each (all staff, and US or adjusted); these are the all-employee figures SEC requires.
REVIEWED = {
    "0001144215-26-000066": (22195, 15910809),    # AYI, all associates
    "0001308179-26-000290": (45138, 21532448),    # CTSH, "SEC-required pay ratio disclosure"
    "0000914475-26-000015": (273341, 13448935),   # NBIX, annual total compensation (the other pair is base salary)
    "0001097864-26-000010": (14060, 17678866),    # ON, all employees
    "0001104659-26-135848": (144805, 16542440),   # SMPL, the Total column
    "0001104659-26-040386": (84442, 3135628),     # VNO, all employees
    "0001104659-26-116700": (62786, 158359009867),  # TSLA, stated ratio 2,522,203 to 1
}


def score(pay, reference):
    return round(max(LOW, min(HIGH, 50 + SLOPE * math.log2(pay / reference))), 1)


def compare(rows, sic, oldest):
    """Stage 2: score every verified figure against its industry. No download."""
    by, every, seen = C.defaultdict(list), [], set()
    use = {t: r for t, r in rows.items() if r.get("median_pay") and r["filed"] >= oldest}
    for t, r in sorted(use.items()):
        r["industry_group"] = se.ff30_group(sic.get(t)) if sic.get(t) else None
        if r["cik"] not in seen:                            # GOOG and GOOGL are one company
            seen.add(r["cik"])
            by[r["industry_group"]].append(r["median_pay"])
            every.append(r["median_pay"])
    for t, r in rows.items():
        r.pop("u6", None)
        r["measured"] = t in use
        if t in use:
            g = r["industry_group"]
            own = g is not None and len(by[g]) >= GROUP_MIN
            r["reference"] = round(st.median(by[g] if own else every))
            r["reference_group"] = g if own else "all companies"
            r["u6"] = score(r["median_pay"], r["reference"])
    return use, by, every


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--cache")
    args = ap.parse_args()
    out = Path(args.out).expanduser() if args.out else HERE / "data" / "gov"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "worker_pay.json"
    cache = Path(args.cache).expanduser() if args.cache else None
    today = date.today()
    oldest = str(today - timedelta(days=MAX_AGE_DAYS))
    shared = Path(tempfile.gettempdir()) / f"hi_sec_lists_{today}"      # filled by sec_filing_n5.py earlier in the run
    hdr = ast.literal_eval(re.search(r"^SEC_HEADERS\s*=\s*(\{.*?\})", (HERE / "data_collector.py").read_text(), re.M | re.S).group(1))
    old = {}
    for p in (target, HERE / "data" / "gov" / "worker_pay.json"):
        if p.exists():
            old = json.load(open(p))
            break
    kept = old.get("companies") or {}

    def fetch(url):
        for i in range(3):
            try:
                body = urlopen(Request(url, headers=hdr), timeout=90).read()
                time.sleep(0.12)                            # SEC allows 10 requests a second
                return body
            except Exception:
                if i == 2:
                    raise
                time.sleep(2 * (i + 1))

    def filing_list(name):
        for d in ([cache / "subm"] if cache else []) + [shared]:
            if (d / name).exists():
                return json.load(open(d / name))
        return json.loads(fetch(f"https://data.sec.gov/submissions/{name}"))

    def passages(t, cik, acc, doc):
        f = cache / "filing_passages" / f"{t}.json" if cache else None
        if f and f.exists():
            saved = json.load(open(f))
            if (saved.get("forms", {}).get("DEF 14A") or [None, None])[1] == acc and "pay" in saved:
                return saved["pay"]
        page = fetch(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}").decode("utf-8", "replace")
        return reader.pay_passages(reader.to_text(page))

    recs = json.load(open(HERE / "data" / "sec" / "all_companies.json"))
    recs = recs.get("companies", []) if isinstance(recs, dict) else recs
    rows, failed, read_now, streak = {}, [], 0, 0
    for r in sorted((r for r in recs if isinstance(r, dict) and r.get("ticker")), key=lambda r: str(r["ticker"])):
        t = str(r["ticker"]).upper()
        cik = sec_index.get_cik(t)
        if not cik:
            continue
        cik = int(cik)
        prev = kept.get(t) if (kept.get(t) or {}).get("cik") == cik else None
        try:
            if streak >= 15:
                raise RuntimeError("SEC not answering; not asked")
            b = filing_list(f"CIK{cik:010d}.json")["filings"]["recent"]
            i = next((i for i, f in enumerate(b["form"]) if f == "DEF 14A" and b["filingDate"][i] >= oldest), None)
            if i is None:
                rows[t] = {"cik": cik, "status": "no proxy statement"}
                streak = 0
                continue
            acc, filed, doc = b["accessionNumber"][i], b["filingDate"][i], b["primaryDocument"][i]
            held = (prev or {}).get("held") or {}
            if prev and acc not in REVIEWED and READER in (prev.get("reader") if prev.get("accession") == acc else None,
                                                           held.get("reader") if held.get("accession") == acc else None):
                rows[t] = prev
                streak = 0
                continue
            got = ("reviewed", None, *REVIEWED[acc]) if acc in REVIEWED else reader.read(passages(t, cik, acc, doc))
            read_now += acc not in REVIEWED
            streak = 0
        except Exception as e:
            failed.append(t)
            streak += 1
            if prev:
                rows[t] = prev
            print(f"   {t}: not read ({e}); " + ("kept its last record" if prev else "no earlier record"))
            continue
        row = {"cik": cik, "status": got[0] if got else "not found", "reader": READER, "filed": filed, "accession": acc,
               "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"}
        if got and got[0] in ("verified", "reviewed"):
            row.update(median_pay=round(got[2]), ceo_pay=round(got[3]), ceo_pay_ratio=round(got[3] / got[2], 2))
        # Keep-last-good 2026-12-25: SMCI's new proxy could not be read and replaced a verified record with nothing.
        before = prev and prev.get("accession") != acc and prev.get("median_pay")
        why = None
        if before and prev["filed"] >= oldest and acc not in REVIEWED:
            if not row.get("median_pay"):
                why = f"new proxy {row['status']}"
            elif not 1 / JUMP <= got[2] / before <= JUMP:
                why = f"median {before:,} -> {round(got[2]):,}"
        if why:
            row = {**prev, "held": {"accession": acc, "filed": filed, "url": row["url"], "why": why, "reader": READER}}
        rows[t] = row

    sic = {str(r["ticker"]).upper(): (r.get("n_signals") or {}).get("sic") for r in recs if isinstance(r, dict) and r.get("ticker")}
    use, by, every = compare(rows, sic, oldest)
    review = [f"{t}: {r['held']['why']}, filed {r['held']['filed']}; using {r['median_pay']:,} from {r['filed']}  {r['held']['url']}"
              for t, r in sorted(use.items()) if r.get("held")]
    if len(every) < 100:
        print(f"   only {len(every)} companies with a verified figure: nothing written")
        return 1
    result = {"source": "SEC proxy statements (DEF 14A), Reg S-K Item 402(u)",
              "meta": {"built": str(today), "measured": len(use), "failed": failed, "all_median": round(st.median(every)),
                       "rule": f"max({LOW}, min({HIGH}, 50 + {SLOPE} x log2(median pay / industry median)))",
                       "group_medians": {str(g): [round(st.median(v)), len(v)] for g, v in sorted(by.items(), key=lambda x: str(x[0]))}},
              "companies": dict(sorted(rows.items()))}
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=1))
    tmp.replace(target)
    v = sorted(r["u6"] for r in use.values())
    q = st.quantiles(v, n=10)
    print(f"\nU.6 worker pay: {len(use)} measured of {len(rows)}; proxies read now {read_now}; not read tonight {len(failed)}; {dict(C.Counter(r['status'] for r in rows.values()))}")
    print(f"   median pay {st.median(every):,.0f}; U.6 tenth {q[0]:.0f}, middle {st.median(v):.0f}, ninetieth {q[8]:.0f}; at {LOW}: {sum(x <= LOW for x in v)}, at {HIGH}: {sum(x >= HIGH for x in v)}")
    print(f"   REVIEW, kept on the last record: {len(review)}")
    for x in review:
        print(f"      {x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
