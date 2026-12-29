#!/usr/bin/env python3
"""People and AI: worker counts, job-cut notices and stock buybacks from SEC filings. Shown, NOT scored (2026-12-28, asked for by Aaron).

    python3 people_ai.py                 # nightly: updates data/gov/worker_counts.json and data/gov/people_ai.json

  worker counts   H.1 is scored on these. A new annual report replaces the count only when it states it in the same sentence as last
                  year and the number moved by less than half; otherwise the last checked count stays and the company is listed for
                  a person to read.
  job cuts        8-K notices under Item 2.05. The ones in job_cuts_reviewed.json were read by hand and say what was cut. A newer
                  one is shown only as a notice, with its date and link, until it has been read.
  buybacks, sales SEC XBRL frames, once a week: the latest fiscal year, and sales the year before.

News, job boards and reviews are not used: they measured how much a company is written about (measured 2026-12-01).
"""
import ast
import difflib
import json
import re
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
GOV = HERE / "data" / "gov"
TODAY = date.today()
SINCE, OLDEST = str(TODAY - timedelta(days=730)), str(TODAY - timedelta(days=550))
BUYBACK = "PaymentsForRepurchaseOfCommonStock"
NUMBER = r"\d{1,3}(?:,\d{3})+|\d{2,3}(?!\d|,\d|\.\d)"


def shape(s):
    s = re.sub(r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:,\s*20\d\d)?", "DATE", s or "")
    return re.sub(r"\d[\d,.]*", "#", re.sub(r"20\d\d", "YEAR", s)).lower()[:400].split()


def same_way(old, sents):
    """The sentence of a new report worded like the old one, and the number standing where the old number stood."""
    best = max(((difflib.SequenceMatcher(None, shape(old["sentence"]), shape(s)).ratio(), s) for s in sents if re.search(NUMBER, s)), default=(0, ""))
    if best[0] < 0.85:
        return None, None
    def numbers(s):
        return [int(re.sub(r"\D", "", m)) for m in re.findall(r"\d{1,3}(?:,\d{3})+|(?<![\d,.])\d{2,3}(?![\d,.]*\d)", re.sub(r"(\d+(?:\.\d+)?) million", lambda m: f"{round(float(m.group(1)) * 1e6):,}", s))]
    a, b = numbers(old["sentence"]), numbers(best[1])
    if old["n"] not in a or len(a) != len(b):
        return None, None
    n = b[a.index(old["n"])]
    return (n, best[1][:400]) if 0.5 < n / old["n"] < 2 else (None, None)


def main():
    from proxy_pay_reader import to_text
    from worker_facts_n3 import item1, sentences
    hdr = ast.literal_eval(re.search(r"^SEC_HEADERS\s*=\s*(\{.*?\})", (HERE / "data_collector.py").read_text(), re.M | re.S).group(1))
    shared = Path(tempfile.gettempdir()) / f"hi_sec_lists_{TODAY}"          # filled by sec_filing_n5.py earlier in the run
    counts = json.load(open(GOV / "worker_counts.json"))
    seen = json.load(open(GOV / "job_cuts_reviewed.json"))["notices"]
    target = GOV / "people_ai.json"
    old = json.load(open(target)) if target.exists() else {"meta": {}, "companies": {}}
    facts = json.load(open(GOV / "worker_facts.json"))["companies"]
    ciks = {t: int(x["cik"]) for t, x in facts.items() if x.get("cik") and x.get("url")}

    def get(url):
        for i in range(3):
            try:
                body = urlopen(Request(url, headers=hdr), timeout=120).read()
                time.sleep(0.15)
                return body
            except HTTPError as e:
                if e.code == 404 or i == 2:
                    raise
            except Exception:
                if i == 2:
                    raise
            time.sleep(3 * (i + 1))

    out = {t: {} for t in ciks}
    review, updated, failed = [], 0, 0
    for t, cik in sorted(ciks.items()):
        name = f"CIK{cik:010d}.json"
        if not (shared / name).exists():                    # no filing list tonight: keep what we had
            out[t]["new_cuts"] = (old["companies"].get(t) or {}).get("new_cuts") or []
            continue
        b = json.load(open(shared / name))["filings"]["recent"]
        at = lambda i: f"https://www.sec.gov/Archives/edgar/data/{cik}/{b['accessionNumber'][i].replace('-', '')}/{b['primaryDocument'][i]}"
        out[t]["new_cuts"] = [{"filed": b["filingDate"][i], "url": at(i)} for i, f in enumerate(b["form"])
                              if f == "8-K" and "2.05" in (b["items"][i] or "") and b["filingDate"][i] >= SINCE and b["accessionNumber"][i].replace("-", "") not in seen]
        c = counts["companies"].get(t)
        i = next((i for i, f in enumerate(b["form"]) if f == "10-K"), None)
        if not c or i is None or b["reportDate"][i] <= c["as_of"] or at(i) == c["url"]:
            continue
        try:
            n = None
            if c.get("sentence") and c.get("n"):
                n, s = same_way(c, [x for x, _ in sentences(item1(to_text(get(at(i)).decode("utf-8", "replace"))))])
            if n:
                counts["companies"][t] = {"n": n, "as_of": b["reportDate"][i], "url": at(i), "how": "worded as in the report before", "sentence": s,
                                          "before": {"n": c["n"], "as_of": c["as_of"], "url": c["url"]}}
                updated += 1
            else:
                review.append(t)
        except Exception as e:
            failed += 1
            print(f"   {t}: {type(e).__name__}: {e}")

    weekly = old["meta"].get("frames_read") or ""
    if weekly > str(TODAY - timedelta(days=7)):
        for t in out:
            for k in ("buybacks", "sales"):
                if (old["companies"].get(t) or {}).get(k):
                    out[t][k] = old["companies"][t][k]
    else:
        sec = json.load(open(HERE / "data/sec/all_companies.json"))
        m = {str(r.get("ticker")).upper(): r.get("m_signals") or {} for r in (sec.get("companies", []) if isinstance(sec, dict) else sec) if isinstance(r, dict)}
        # Plain US-GAAP names only: "ifrs-full:Revenue" or "Revenues (10-K filed ...)" is not a frame, and one bad address stopped them all (2026-12-29).
        tags = {BUYBACK} | {x["revenue_concept"] for x in m.values() if re.fullmatch(r"[A-Za-z]+", x.get("revenue_concept") or "") and x.get("revenue_source") == "SEC" and x.get("revenue_currency") == "USD"}
        rows, whose = {}, {}
        for t, c in ciks.items():
            whose.setdefault(c, []).append(t)
        try:
            for tag in sorted(tags):
                for y in range(TODAY.year - 2, TODAY.year + 1):
                    try:
                        data = json.loads(get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{y}.json"))["data"]
                    except HTTPError as e:
                        if e.code == 404:
                            continue
                        raise
                    for x in data:
                        if int(x["cik"]) in whose and 340 <= (date.fromisoformat(x["end"]) - date.fromisoformat(x["start"])).days <= 385:
                            for t in whose[int(x["cik"])]:
                                rows.setdefault((t, tag), {})[x["end"]] = x["val"]
            weekly = str(TODAY)
        except Exception as e:
            print(f"   SEC did not answer for the yearly figures ({type(e).__name__}); last ones kept")
        for t in out:
            prev = old["companies"].get(t) or {}
            got = rows.get((t, BUYBACK)) if weekly == str(TODAY) else None
            if got and max(got) >= OLDEST and 0 < got[max(got)] < 2e11:
                out[t]["buybacks"] = {"end": max(got), "val": got[max(got)]}
            elif weekly != str(TODAY) and prev.get("buybacks"):
                out[t]["buybacks"] = prev["buybacks"]
            r = rows.get((t, (m.get(t) or {}).get("revenue_concept"))) if weekly == str(TODAY) else None
            end = (m.get(t) or {}).get("revenue_period_end")
            if r and end:
                before = [v for e, v in r.items() if 350 <= (date.fromisoformat(end) - date.fromisoformat(e)).days <= 380]
                now = (m[t] or {}).get("revenue")
                if len(before) == 1 and before[0] > 0 and now and 0.2 < now / before[0] < 5:
                    out[t]["sales"] = {"end": end, "now": now, "before": before[0]}
            elif prev.get("sales"):
                out[t]["sales"] = prev["sales"]

    for p, d in ((GOV / "worker_counts.json", {**counts, "companies": dict(sorted(counts["companies"].items()))}),
                 (target, {"source": "SEC filings: 8-K Item 2.05 notices, and XBRL cash flow and income statements",
                           "meta": {"built": str(TODAY), "frames_read": weekly, "to_read_by_hand": sorted(review)}, "companies": {t: v for t, v in sorted(out.items()) if any(v.values())}})):
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    print(f"People and AI: worker counts updated {updated}, waiting to be read {len(review)} {review[:12]}, not read {failed}; "
          f"new job-cut notices {sum(len(v.get('new_cuts') or []) for v in out.values())}; buybacks {sum('buybacks' in v for v in out.values())}; sales both years {sum('sales' in v for v in out.values())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
