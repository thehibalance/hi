#!/usr/bin/env python3
"""N.5 filing discipline from SEC's own filing lists (US federal public domain). Decided by Aaron 2026-12-22.

    python3 sec_filing_n5.py                              # nightly: writes data/gov/sec_filing_n5.json
    python3 sec_filing_n5.py --out ~/.hi_cache/n5/dry     # dry run: writes there, the repo is untouched
    python3 sec_filing_n5.py --cache ~/.hi_cache/subm     # reads saved filing lists first, for a local run

Two events, over the last three years, each listed in the output with its accession number:
  late report   a 10-K, 10-Q or 20-F filed after its SEC deadline, where the company itself filed a late notice.
                Due 60 / 75 / 90 days after the period for a 10-K and 40 / 40 / 45 for a 10-Q (large accelerated /
                accelerated / non-accelerated), four months for a 20-F, moved to the next business day (Rule 0-3).
                A notice filed by one business day after that adds 15 calendar days (10-K, 20-F) or 5 (10-Q), again
                moved to a business day (Rule 12b-25; SEC C&DI 135.03). A report inside that extension is on time.
  restatement   an 8-K with Item 4.02: earlier financial statements should no longer be relied on. Filings within
                180 days of the first are the same restatement (a company often extends it to more periods).

N.5 = max(10, 50 - 10 x late reports - 20 x restatements). It only lowers. A company with neither event is not
measured: about 97% of companies have a clean record, so a clean record tells nobody apart.
The 10 and the 20 are HI Grade's judgement (wrong numbers are worse than late ones), not an SEC scale.

Never scored, printed as REVIEW instead: a report that looks late but has no late notice (often a period or
new-registrant quirk, or an SEC disaster-relief order, which is not visible here), a company's first periodic report,
and a report whose cover page does not give a filer category. After checking one by hand, add it to REVIEWED_LATE to
count it, or to REVIEWED_ON_TIME to stop listing it, as "TICKER FORM PERIOD".

A company whose filing list cannot be fetched keeps its last dated record; its events still expire after three years.
40-F filers have no late test (their deadline is the home country's) but their restatements would count.
"""
import argparse
import ast
import calendar
import html
import json
import re
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

import sec_index

VERSION = "sec_filing_n5.py v1.0"
HERE = Path(__file__).resolve().parent
LATE_PTS, RESTATE_PTS, FLOOR = 10, 20, 10
SAME_RESTATEMENT_DAYS = 180
PERIOD_TOLERANCE_DAYS = 10      # a 52/53-week filer's notice may give the month end, its report the exact day
# Some companies type the notice's own date where the period belongs. Such a notice goes to the latest report of its
# form whose period ended this many days before the notice.
NOTICE_AFTER_PERIOD_DAYS = {"10-Q": (20, 55), "10-K": (30, 105), "20-F": (90, 135)}
REVIEWED_LATE = {
    "QUBT 10-Q 2024-06-30": "2026-12-22: due 2024-08-14, filed 2024-10-02, the same day as the late first-quarter report; no notice for it",
}
REVIEWED_ON_TIME = {}
DAYS = {"10-K": {"L": 60, "A": 75, "N": 90}, "10-Q": {"L": 40, "A": 40, "N": 45}}
EXT = {"10-K": 15, "20-F": 15, "10-Q": 5}
# Federal offices closed by executive order. Counting a day as closed can only make a deadline later.
CLOSED = {date(2024, 12, 24), date(2025, 1, 9), date(2025, 12, 24), date(2025, 12, 26)}


def window_start(today):
    return today - timedelta(days=3 * 365 + 1)


def _nth(y, m, weekday, n):
    d = date(y, m, 1)
    return d + timedelta(days=(weekday - d.weekday()) % 7 + 7 * (n - 1))


def _holidays(y):
    last_monday_may = date(y, 5, 31) - timedelta(days=date(y, 5, 31).weekday())
    fixed = (date(y, 1, 1), date(y, 6, 19), date(y, 7, 4), date(y, 11, 11), date(y, 12, 25))
    seen = {d + timedelta(days={5: -1, 6: 1}.get(d.weekday(), 0)) for d in fixed}
    return seen | {_nth(y, 1, 0, 3), _nth(y, 2, 0, 3), last_monday_may, _nth(y, 9, 0, 1), _nth(y, 10, 0, 2), _nth(y, 11, 3, 4)}


_HOL = {}


def business_day(d):
    """d, or the next day SEC is open."""
    while True:
        for y in (d.year, d.year + 1):      # a Saturday Jan 1 is observed on Dec 31
            if y not in _HOL:
                _HOL[y] = _holidays(y)
        if d.weekday() < 5 and d not in _HOL[d.year] and d not in _HOL[d.year + 1] and d not in CLOSED:
            return d
        d += timedelta(days=1)


def deadlines(kind, period, category):
    """(due date, end of the late-notice extension)"""
    if kind == "20-F":
        y, m = (period.year, period.month + 4) if period.month <= 8 else (period.year + 1, period.month - 8)
        last = calendar.monthrange(y, m)[1]
        month_end = (period + timedelta(days=1)).day == 1
        d = date(y, m, last if month_end else min(period.day, last))
    else:
        d = period + timedelta(days=DAYS[kind][category])
    due = business_day(d)
    return due, business_day(due + timedelta(days=EXT[kind]))


def category_code(text):
    s = html.unescape(re.sub(r"<[^>]+>", " ", text or "")).lower().replace("\u2010", "-").replace("\u2011", "-")
    return "N" if re.search(r"non.?accel", s) else "L" if re.search(r"large\s+accel", s) else "A" if "accel" in s else None


def restatements(filings, start):
    """First 8-K of each restatement in the window; later ones within SAME_RESTATEMENT_DAYS belong to it."""
    out, last = [], None
    for f in filings:
        if f["form"] == "8-K" and "4.02" in f["items"]:
            if last is None or (f["filed"] - last).days > SAME_RESTATEMENT_DAYS:
                last = f["filed"]
                if last >= start:
                    out.append({"filed": str(last), "accession": f["acc"]})
    return out


def late_reports(filings, category_now, cover, today, ticker=""):
    """(late, review). cover(filing) reads the filer category from that report's own cover page."""
    start = window_start(today)
    periodic = [f for f in filings if f["form"] in EXT and f["period"]]
    first = periodic[0]["acc"] if periodic else None
    reports, notices = {}, []
    for f in periodic:
        reports.setdefault((f["form"], f["period"]), f)     # the first filing for a period is the one that was due
    for f in filings:
        m = re.fullmatch(r"NT (10-K|10-Q|20-F)", f["form"])
        if m:
            notices.append((m.group(1), f))
    by_report, orphan = {}, []
    for kind, n in notices:
        near = [r for (k, p), r in reports.items() if k == kind and n["period"]
                and abs((p - n["period"]).days) <= PERIOD_TOLERANCE_DAYS]
        if not near:
            lo, hi = NOTICE_AFTER_PERIOD_DAYS[kind]
            near = sorted((r for (k, p), r in reports.items() if k == kind and lo <= (n["filed"] - p).days <= hi
                           and r["filed"] >= n["filed"]), key=lambda r: r["period"], reverse=True)
        if near:
            by_report.setdefault(near[0]["acc"], n)
        else:
            orphan.append((kind, n))
    late, review = [], []

    def record(kind, period, due, ext, filed, notice, cat, basis, acc):
        limit = ext or due
        return {"form": kind, "period": str(period), "due": str(due), "extended_to": str(ext) if ext else None,
                "filed": str(filed) if filed else None, "days_late": ((filed or today) - limit).days,
                "notice": str(notice["filed"]) if notice else None, "category": cat, "category_from": basis,
                "accession": acc}

    for (kind, period), r in sorted(reports.items(), key=lambda x: x[1]["filed"]):
        name = f"{ticker} {kind} {period}"
        if r["filed"] < start or name in REVIEWED_ON_TIME:
            continue
        n = by_report.get(r["acc"])

        def judge(cat):
            due, ext = deadlines(kind, period, cat)
            valid = bool(n) and n["filed"] <= business_day(due + timedelta(days=1))
            return due, (ext if valid else None), r["filed"] > (ext if valid else due)

        cat, basis = category_now, "current category"
        due, ext, bad = judge(cat)
        if bad and kind != "20-F":
            own = cover(r)
            if own:
                cat, basis = own, "report cover page"
                due, ext, bad = judge(cat)
            else:
                basis = "current category; cover page not readable"
        if not bad:
            continue
        rec = record(kind, period, due, ext, r["filed"], n, cat if kind != "20-F" else None, basis if kind != "20-F" else None, r["acc"])
        if name in REVIEWED_LATE:
            late.append(rec)
        elif r["acc"] == first:
            review.append({**rec, "why": "first periodic report"})
        elif not n:
            review.append({**rec, "why": "no late notice"})
        elif "not readable" in basis:
            review.append({**rec, "why": "no filer category on the cover page"})
        else:
            late.append(rec)
    for kind, n in orphan:
        # With no usable period, the notice date itself stands in: the deadline only comes out later, never earlier.
        period = n["period"] or n["filed"]
        name = f"{ticker} {kind} {period}"
        if n["filed"] < start or name in REVIEWED_ON_TIME:
            continue
        due, ext = deadlines(kind, period, "N")        # no report to read a category from: the longest deadline
        if today <= ext:
            continue
        rec = record(kind, period, due, ext, None, n, "N" if kind != "20-F" else None, "longest deadline", n["acc"])
        if name in REVIEWED_LATE:
            late.append(rec)
        else:
            review.append({**rec, "why": "a late notice with no report for its period"})
    return late, review


def score(n_late, n_restated):
    return max(FLOOR, 50 - LATE_PTS * n_late - RESTATE_PTS * n_restated)


def parse_filings(blocks):
    out = []
    for b in blocks:
        n = len(b.get("form", []))
        col = {k: (b.get(k) or [""] * n) for k in ("form", "filingDate", "reportDate", "items", "accessionNumber", "primaryDocument")}
        for i in range(n):
            p = col["reportDate"][i]
            out.append({"form": col["form"][i], "filed": date.fromisoformat(col["filingDate"][i]),
                        "period": date.fromisoformat(p) if p else None, "items": col["items"][i] or "",
                        "acc": col["accessionNumber"][i], "doc": col["primaryDocument"][i]})
    return sorted(out, key=lambda f: (f["filed"], f["acc"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="write here instead of data/gov")
    ap.add_argument("--cache", help="folder of saved SEC filing lists to read before downloading")
    args = ap.parse_args()
    out = Path(args.out).expanduser() if args.out else HERE / "data" / "gov"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "sec_filing_n5.json"
    cache = Path(args.cache).expanduser() if args.cache else None
    today = date.today()
    shared = Path(tempfile.gettempdir()) / f"hi_sec_lists_{today}"
    start = window_start(today)
    hdr = ast.literal_eval(re.search(r"^SEC_HEADERS\s*=\s*(\{.*?\})", (HERE / "data_collector.py").read_text(), re.M | re.S).group(1))

    old = {}
    for p in (target, HERE / "data" / "gov" / "sec_filing_n5.json"):
        if p.exists():
            old = json.load(open(p))
            break
    covers = dict(old.get("cover_category") or {})

    def fetch(url, tries=3):
        for i in range(tries):
            try:
                body = urlopen(Request(url, headers=hdr), timeout=60).read()
                time.sleep(0.12)                            # SEC allows 10 requests a second
                return body
            except Exception:
                if i == tries - 1:
                    raise
                time.sleep(2 * (i + 1))

    def filing_list(name):
        if cache and (cache / name).exists():
            return json.load(open(cache / name))
        body = fetch(f"https://data.sec.gov/submissions/{name}")
        shared.mkdir(parents=True, exist_ok=True)           # worker_pay_u6.py reads the same lists later in the run
        (shared / name).write_bytes(body)
        return json.loads(body)

    recs = json.load(open(HERE / "data" / "sec" / "all_companies.json"))
    recs = recs.get("companies", []) if isinstance(recs, dict) else recs
    names = {str(r["ticker"]).upper(): r.get("company") or "" for r in recs if isinstance(r, dict) and r.get("ticker")}
    companies, no_cik, failed, streak = {}, [], [], 0
    for t in sorted(names):
        cik = sec_index.get_cik(t)
        if not cik:
            no_cik.append(t)
            continue
        try:
            if streak >= 15:
                raise RuntimeError("SEC not answering; not asked")
            s = filing_list(f"CIK{int(cik):010d}.json")
            blocks = [s["filings"]["recent"]]
            for page in s["filings"].get("files") or []:
                if (page.get("filingTo") or "") >= str(start - timedelta(days=SAME_RESTATEMENT_DAYS)):
                    blocks.append(filing_list(page["name"]))
            filings = parse_filings(blocks)
            streak = 0
        except Exception as e:
            failed.append(t)
            streak += 1
            kept = (old.get("companies") or {}).get(t)
            if kept:
                companies[t] = kept
            print(f"   {t}: filing list not read ({e}); " + ("kept the record of " + kept["checked"] if kept else "no earlier record"))
            continue

        def cover(f):
            if f["acc"] not in covers:
                try:
                    page = fetch(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{f['acc'].replace('-', '')}/{f['doc']}").decode("utf-8", "replace")
                except Exception as e:
                    print(f"   {t}: cover page of {f['acc']} not read ({e})")
                    return None
                m = re.search(r'<ix:nonNumeric\b[^>]*\bname="dei:EntityFilerCategory"[^>]*>(.*?)</ix:nonNumeric>', page, re.S | re.I)
                covers[f["acc"]] = category_code(m.group(1)) if m else None
            return covers[f["acc"]]

        late, review = late_reports(filings, category_code(s.get("category")) or "N", cover, today, t)
        companies[t] = {"company": names[t], "cik": int(cik), "checked": str(today),
                        "late_reports": late, "restatements": restatements(filings, start), "review": review}

    # One pass over every record, kept ones included, so an event expires three years after it was filed.
    for r in companies.values():
        r["late_reports"] = [x for x in r["late_reports"] if (x["filed"] or x["notice"]) >= str(start)]
        r["restatements"] = [x for x in r["restatements"] if x["filed"] >= str(start)]
        n, k = len(r["late_reports"]), len(r["restatements"])
        r["status"] = "measured" if n + k else "no event"
        r["n5"] = score(n, k) if n + k else None

    seen = {x["accession"] for r in companies.values() for x in r["late_reports"] + r["review"]}
    result = {"source": "SEC EDGAR filing lists (Form 12b-25, periodic reports, 8-K Item 4.02)",
              "meta": {"version": VERSION, "built": str(today), "window_from": str(start), "companies": len(companies),
                       "measured": sum(r["status"] == "measured" for r in companies.values()), "no_cik": no_cik, "failed": failed,
                       "rule": f"max({FLOOR}, 50 - {LATE_PTS} x late reports - {RESTATE_PTS} x restatements)"},
              "cover_category": {a: c for a, c in sorted(covers.items()) if c or a in seen},
              "companies": companies}
    if not companies:
        print("   no filing list could be read and there is no earlier file: nothing written")
        return 1
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=1))
    tmp.replace(target)

    print(f"\nN.5 filing discipline: {len(companies)} companies, {result['meta']['measured']} measured, {len(no_cik)} without a CIK, "
          f"{len(failed)} not read tonight. Window from {start}")
    for t, r in sorted(companies.items(), key=lambda x: (x[1]["n5"] or 99, x[0])):
        if r["status"] == "measured":
            print(f"   {t:6} N.5 {r['n5']}  {r['company']}")
            for x in r["late_reports"]:
                print(f"            late  {x['form']} for {x['period']}: deadline {x['extended_to'] or x['due']}, filed {x['filed'] or 'NOT FILED'} "
                      f"({x['days_late']} days late; notice {x['notice']}; {x['category'] or 'four months'})")
            for x in r["restatements"]:
                print(f"            restatement  8-K {x['filed']}")
    todo = [(t, x) for t, r in sorted(companies.items()) for x in r["review"]]
    print(f"   REVIEW, not scored: {len(todo)}")
    for t, x in todo:
        print(f"            {t:6} {x['form']} for {x['period']}: deadline {x['extended_to'] or x['due']}, filed {x['filed'] or 'NOT FILED'} ({x['why']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
