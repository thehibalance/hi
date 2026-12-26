#!/usr/bin/env python3
"""N.3 worker disclosure: how many facts a company gives the public about its workers. Decided by Aaron 2026-12-26.

    python3 worker_facts_n3.py                          # nightly: writes data/gov/worker_facts.json
    python3 worker_facts_n3.py --out DIR                # dry run: writes there, the repo is untouched
    python3 worker_facts_n3.py --cache ~/.hi_cache/tenk # local run: reads reports saved there first

Source: Item 1 of the latest 10-K. Regulation S-K Item 101(c) makes every company describe its workforce there and leaves it
to the company which facts to give. Ten facts count the same: turnover, injuries, full and part time, where people work,
union coverage, training, starting pay, a survey result, time with the company, and promotion from inside. A fact is a number
or a plain statement ("none of our employees are represented by a union"); length and tone count for nothing.

  N.3 = min(80, 34 + 8 x facts): the typical company gives 2 and scores 50 (measured 2026-12-26: 954 reports, median 2)

It scores whether the fact is given, not whether it is good. Shares of women or minorities are shown and not scored.
Companies that file 20-F or 40-F have no such section and are not measured. A report whose worker section cannot be found is
not measured, never scored low. A report is downloaded once, when it is new or the reader changes; one that cannot be
fetched keeps the last record.
"""
import argparse
import ast
import collections as C
import gzip
import json
import re
import statistics as st
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

import sec_index
from proxy_pay_reader import to_text

READER = "worker_facts v1"
HERE = Path(__file__).resolve().parent
NONE, EACH, HIGH, TYPICAL, MAX_AGE_DAYS = 34, 8, 80, 2, 550
SHOWN_ONLY = "women or minorities"


def score(n):
    return float(min(HIGH, NONE + EACH * n))


NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
PCT = r"(?:\d{1,3}(?:\.\d+)?\s?(?:%|percent)|(?:one|two|three)[- ](?:half|third|thirds|quarter|quarters|fourths?|fifths?)|half|majority)"
PPL = r"(?:employees|associates|team members|teammates|colleagues|workers|workforce|personnel|people|staff|crew ?members|partners|persons|headcount)"
P1 = r"\d{1,3}(?:\.\d+)?\s?(?:%|percent)"
GAP = r"[^.;]"
STAFF = r"(?:employees?|associates?|team members?|teammates?|colleagues?|co-?workers?|workers?|persons|workforce|staff|crew ?members|headcount|personnel|people)"
UNION = r"(?:(?<!european )(?<!credit )(?<!customs )(?<!soviet )(?<!monetary )\bunions?\b(?! pacific| station| square| city| county| carbide| bank| members? states?)|unionized|collective(?:ly)?[- ]bargain|works? councils?|labor (?:organization|agreement)s?)"
PLACE = r"(?:United States|North America|South America|Europe|Asia|Mexico|Canada|China|India|Latin America|EMEA|APAC|the Americas|Americas|United Kingdom|Puerto Rico|Philippines|Israel|Germany|Middle East)"
# name -> patterns, each tested inside one sentence of the worker section
FACTS = {
    "turnover": [rf"(?:turnover|attrition|(?:{STAFF}|talent|producer) retention|retention (?:rate|of (?:our )?{STAFF}))[^.]{{0,110}}?{P1}", rf"{P1}[^.]{{0,40}}?\b(?:turnover|attrition|{STAFF} retention|retention (?:rate|of (?:our )?{STAFF}))\b"],
    "injuries": [r"(?:TRIR|TRIF|TCIR|LTIR|LTIFR|\bRIR\b|\bDART\b|recordable|lost[- ]time|(?:incident|accident|injury)(?: frequency)? rate)[^%]{0,160}?\b\d{0,2}\.\d{1,3}\b(?!%)",
                 r"\b\d{0,2}\.\d{1,3}\b[^.%]{0,80}(?:TRIR|recordable|lost[- ]time|incident rate|injury rate)", r"\b(?:zero|no) (?:work-related |workplace |employee )?(?:fatalit|fatal inj)"],
    "full and part time": [rf"(?:{NUM}|{P1})(?:(?!full)[^.;\d]){{0,45}}\bpart[- ]\s?time", rf"\bpart[- ]\s?time[^.;\d]{{0,30}}(?:{NUM}|{P1})", rf"(?:{P1}|\ball|substantially all)[^.;]{{0,45}}full[- ]time(?! equivalent)",
                           rf"(?:{NUM}|{P1})(?:(?!full|part)[^.;\d]){{0,40}}\b(?:temporary|seasonal|contingent|contract) (?:and [a-z-]+ )?(?:{STAFF}|labor)"],
    "where they work": [rf"(?:{NUM}|{P1}|\bhalf\b)[^.;]{{0,80}}\b(?:in|outside|within|throughout|across)(?: of)?(?: the| our)? {PLACE}", rf"\b(?:in|outside)(?: of)?(?: the)? {PLACE}[^.;]{{0,40}}(?:{NUM}|{P1})",
                        rf"\b(?:all|substantially all)(?: of)? (?:our|the Company.s) [a-z ]{{0,20}}(?:are|were) (?:located|based|employed)[^.;]{{0,12}} in the United States"],
    "union coverage": [rf"(?:{NUM}|{PCT}|\b(?:none|no|not|neither|nor)\b)[^.;]{{0,170}}{UNION}", rf"{UNION}[^.;]{{0,90}}(?:{NUM}|{P1})[^.;]{{0,30}}(?:{STAFF}|%|percent)"],
    "training": [rf"{NUM}\s?(?:million )?(?:[a-z]+ ){{0,3}}(?:hours|courses)[^.]{{0,90}}(?:training|learning|development course|instruction)", rf"(?:training|learning)[^.]{{0,70}}{NUM}\s?(?:million )?hours", rf"{NUM}\s?(?:million )?(?:[a-z]+ ){{0,3}}(?:training|learning) (?:hours|courses)",
                 r"(?:spent|invested)[^.$]{0,30}\$\s?\d[\d,.]*(?: million| billion)?[^.]{0,60}(?:training|learning|(?:employee|professional|leadership|talent|workforce) development|development and training)"],
    "starting pay": [r"(?:minimum|starting|average|entry)[^.$]{0,60}(?:wage|pay|hourly|rate)[^$]{0,60}\$\s?\d{1,2}(?:\.\d\d)?\b(?!,|\s?(?:million|billion))", r"\$\s?\d{1,2}(?:\.\d\d)?(?: per|/| an)\s?hour[^.]{0,40}(?:minimum|starting)"],
    "survey result": [rf"(?:survey|engagement)[^.]{{0,140}}{P1}", rf"{P1}[^.]{{0,110}}(?:survey|engagement score)", r"engagement (?:score|index)[^.%]{0,40}\b\d{2}\b"],
    "time with company": [rf"(?:tenure|years of service)[^.]{{0,70}}\b\d{{1,2}}(?:\.\d+)?\b(?! percent|%)", r"\b\d{1,2}(?:\.\d+)? years[^.]{0,50}(?:tenure|of service)"],
    "promoted from inside": [rf"{P1}[^.]{{0,100}}(?:promoted|promotions?\b|internal (?:candidates|hires|mobility|talent))", rf"(?:promoted|promotions?\b|filled internally|internal (?:candidates|hires|mobility))[^.]{{0,70}}{P1}", rf"promoted (?:more than |over |approximately |nearly )?{NUM}"],
    "women or minorities": [rf"{P1}[^.]{{0,110}}(?:\bwomen\b|\bfemales?\b|minorit|people of color|racially|ethnic|\bdiverse\b)", rf"(?:\bwomen\b|\bfemales?\b|minorit|people of color|racially|ethnic)[^.]{{0,70}}{P1}"],
}
FACTS = {k: [re.compile(p, re.I) for p in v] for k, v in FACTS.items()}
WORK = re.compile(rf"human capital|\b{PPL}\b|turnover|attrition|retention|recordable|TRIR|{UNION}|tenure|hourly", re.I)
OWN = re.compile(rf"\b{STAFF}\b", re.I)
HEAD = re.compile(r"^(?:our |the )?(?:global |people and |culture and )?(?:human capital|employees|people|team members|associates|workforce|colleagues|talent|team|culture|labor|personnel|employee|employment|turnover|health and safety|safety|training|compensation and benefits)\b.{0,70}$", re.I)
# about something other than its own workers, or a law, a target, or one person's career
NOISE = re.compile(r"(?:customer|client|dollar|revenue|gross|net|resident|tenant|member|subscriber|patient)s?[- ](?:based )?(?:net )?(?:retention|tenure|turnover)|retention (?:rate )?of (?:our )?(?:customers|clients)|(?:inventory|portfolio|asset|unit) turnover|net promoter|research and development|tenant contracts|kWh|volunteer|students|same[- ]store|stockholders of record|"
                   r"GDPR|Regulation \(EU\)|Data Protection|worldwide (?:annual )?turnover|annual (?:global )?turnover|global turnover of|court|statute|(?<!Health )\bAct\b|SB \d|trademark|patent|FDA\b|\b(?:Mr|Ms|Mrs|Dr)\.|\b(?:she|he) (?:has|served|joined|was|held)|executive officers?|has served as|suppliers?.{0,40}(?:commit|require)", re.I)
TARGET = re.compile(r"\bby (?:the end of )?20(?:2[7-9]|[34]\d)\b|\b(?:goal|target|ambition|aim|commitment) (?:is|of|for|to)\b", re.I)
DONE = re.compile(r"\b(?:was|were|achieved|maintained|reported|recorded|had)\b", re.I)
STRONG = re.compile(r"collective(?:ly)?[- ]bargain|labor union|represented by", re.I)
# who may use a benefit is not a statement of who works there
BENEFIT = re.compile(r"401\(k\)|eligible|benefits?\b|insurance|defined contribution|retirement|assistance program|access to|grants?\b|service award|recognition|equivalent employees figure", re.I)
ROW = re.compile(rf"^(?:{PLACE}|U\.?S\.?|International|Total U\.?S\.?|Asia[- ]Pacific|Other countries)\W{{0,6}}(?:{NUM})\s?%?", re.I)


def item1(text):
    """Item 1 (Business), up to Item 1A: the longest stretch between the two headings (a table of contents gives a short one).
    Headings are compared with spaces and punctuation removed, because many files split them ("B USINESS"). A report without
    those headings is read up to the notes of its financial statements."""
    pos, a, b = 0, [], []
    L = text.split("\n")
    q = [re.sub(r"[^a-z0-9]", "", x.lower()) if len(x) < 160 else "" for x in L]
    for k, x in enumerate(L):
        two = q[k] + (q[k + 1] if k + 1 < len(q) else "")
        if re.match(r"items?[1i](?:and2|2)?(?:description|general|our)*business", two) or q[k] in ("businesssummary", "businessoverview", "business"):
            a.append(pos)
        elif (re.match(r"item1a", q[k]) or q[k] == "riskfactors") and "\u201c" not in x and '"' not in x and "\u2022" not in x:
            b.append(pos)
        pos += len(x) + 1
    best = max(((y - x, x, y) for x in a for y in [next((y for y in b if y > x), None)] if y), default=None)
    if best and best[0] > 8000 and WORK.search(text[best[1]:best[2]]):
        return text[best[1]:best[2]]
    n = [m.start() for m in re.finditer(r"(?im)^\W*notes to (?:the )?consolidated financial statements", text) if m.start() > len(text) * 0.3]
    return text[:n[0]] if n else text[:len(text) // 2]


def sentences(part):
    """[sentence, is it under a worker heading]. Lines cut by page formatting are joined first."""
    lines = [re.sub(r"\s+", " ", x).strip() for x in part.split("\n")]
    lines = [x for x in lines if x and not re.fullmatch(r"(?:page )?[\divx]{1,4}|table of contents|form 10-k", x, re.I)]
    joined = []
    for x in lines:
        if joined and re.match(r"[a-z(,;%]|\d[\d,.]*\s?%?\s?[a-z]", x) and not re.search(r"[.:!?;]$", joined[-1]) and len(joined[-1]) > 25 and len(joined[-1]) < 4000:
            joined[-1] += " " + x
        else:
            joined.append(x)
    out, under = [], 0
    for line in joined:
        if len(line) < 90 and not re.search(r"[.;]$|\d{2}", line):
            under = 60 if HEAD.match(re.sub(r"^[\W\d]+", "", line)) else max(0, under - 8)
            continue
        under = max(0, under - 1)
        if under or WORK.search(line):
            s = re.sub(r"\b(U\. ?S|U\. ?K|No|Inc|Corp|Co|Mr|Ms|Dr|approx|Dec|Jan)\.", lambda m: m.group(0)[:-1] + "\u2024", line)
            out += [[x.replace("\u2024", "."), bool(under)] for x in re.split(r"(?<=[.!?])\s+(?=[A-Z“\"(•◦])", s) if WORK.search(x) or under]
    return out


def facts(sents):
    got, rows, prev = {}, [], ""
    for s, under in sents:
        s = s[:1500].replace("\u2011", "-").replace("\u2010", "-")
        own = bool(OWN.search(s) or OWN.search(prev))       # "Of these, 5,700 were based in ..." follows the headcount
        prev = s
        if NOISE.search(s):
            continue
        if under and len(s) < 120 and ROW.match(s):
            rows.append(s)
        if not (own or under):
            continue
        t = re.sub(r"\bU\. ?S\.?(?: ?A\.)?(?=\W|$)|\bUS\b|\bUSA\b", "United States", s)
        t = re.sub(r"(\d) ?\. ?(\d)", r"\1.\2", t)
        for k, rx in FACTS.items():
            if k in got or (k in ("where they work", "survey result", "time with company") and not own) or (k == "union coverage" and not own and not STRONG.search(s)) or (k in ("turnover", "injuries") and TARGET.search(s) and not DONE.search(s)) or (k in ("full and part time", "where they work", "time with company") and BENEFIT.search(s)):
                continue
            if any(r.search(t) for r in rx):
                got[k] = s[:420]
    if len(rows) >= 2:
        got.setdefault("where they work", " / ".join(rows)[:420])
    return got


def read(text):
    """(facts, status) for one report. The section counts as found only if it states a number of employees or gives a fact."""
    sents = sentences(item1(text))
    got = facts(sents)
    staffed = any(OWN.search(s) and re.search(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{2,3}\b", s) and re.search(r"employ|associates|team members|people|persons|colleagues", s, re.I) for s, _ in sents)
    return got, "read" if got or (staffed and len(sents) >= 8) else "worker section not found"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--cache")
    args = ap.parse_args()
    out = Path(args.out).expanduser() if args.out else HERE / "data" / "gov"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "worker_facts.json"
    cache = Path(args.cache).expanduser() if args.cache else None
    today = date.today()
    oldest = str(today - timedelta(days=MAX_AGE_DAYS))
    shared = Path(tempfile.gettempdir()) / f"hi_sec_lists_{today}"      # filled by sec_filing_n5.py earlier in the run
    hdr = ast.literal_eval(re.search(r"^SEC_HEADERS\s*=\s*(\{.*?\})", (HERE / "data_collector.py").read_text(), re.M | re.S).group(1))
    kept = {}
    for p in (target, HERE / "data" / "gov" / "worker_facts.json"):
        if p.exists():
            kept = json.load(open(p)).get("companies") or {}
            break

    def fetch(url):
        for i in range(3):
            try:
                body = urlopen(Request(url, headers=hdr), timeout=120).read()
                time.sleep(0.12)                            # SEC allows 10 requests a second
                return body
            except Exception:
                if i == 2:
                    raise
                time.sleep(2 * (i + 1))

    recs = json.load(open(HERE / "data" / "sec" / "all_companies.json"))
    recs = recs.get("companies", []) if isinstance(recs, dict) else recs
    rows, failed, read_now, streak = {}, [], 0, 0
    for r in sorted((r for r in recs if isinstance(r, dict) and r.get("ticker")), key=lambda r: str(r["ticker"])):
        t = str(r["ticker"]).upper()
        prev = kept.get(t)
        try:
            saved = cache / f"{t}.json.gz" if cache else None
            if saved and saved.exists():
                x = json.loads(gzip.open(saved, "rt").read())
                if not x.get("text"):
                    rows[t] = {"status": f"files {x.get('form') or 'no annual report'}"}
                    continue
                url, filed, text = x["url"], x["filed"], x["text"]
                cik = int(url.split("/data/")[1].split("/")[0])
            else:
                if streak >= 15:
                    raise RuntimeError("SEC not answering; not asked")
                cik = sec_index.get_cik(t)
                if not cik:
                    continue
                cik, name = int(cik), f"CIK{int(cik):010d}.json"
                b = json.load(open(shared / name)) if (shared / name).exists() else json.loads(fetch(f"https://data.sec.gov/submissions/{name}"))
                b = b["filings"]["recent"]
                i = next((i for i, f in enumerate(b["form"]) if f == "10-K" and b["filingDate"][i] >= oldest), None)
                if i is None:
                    rows[t] = {"status": f"files {next((f for f in b['form'] if f in ('20-F', '40-F')), 'no annual report')}"}
                    streak = 0
                    continue
                filed = b["filingDate"][i]
                url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{b['accessionNumber'][i].replace('-', '')}/{b['primaryDocument'][i]}"
                if prev and prev.get("url") == url and prev.get("reader") == READER:
                    rows[t] = prev
                    streak = 0
                    continue
                text = to_text(fetch(url).decode("utf-8", "replace"))
            got, status = read(text)
            rows[t] = {"cik": cik, "filed": filed, "url": url, "reader": READER, "status": status, "facts": got}
            read_now += 1
            streak = 0
        except Exception as e:
            streak += 1
            failed.append(t)
            if prev:
                rows[t] = prev
            if len(failed) <= 5:
                print(f"   {t}: {type(e).__name__}: {e}; {'last record kept' if prev else 'no record'}")
    for r in rows.values():
        r["measured"] = r["status"] == "read" and r["filed"] >= oldest
        r.pop("n3", None)
        r.pop("count", None)
        if r["measured"]:
            r["count"] = len(set(r["facts"]) - {SHOWN_ONLY})
            r["n3"] = score(r["count"])
    use = [r["count"] for r in rows.values() if r["measured"]]
    if len(use) < 300:
        print(f"   only {len(use)} companies read: nothing written")
        return 1
    c = C.Counter(k for r in rows.values() if r["measured"] for k in r["facts"])
    result = {"source": "SEC annual reports (10-K), Item 1, Reg S-K Item 101(c)",
              "meta": {"built": str(today), "measured": len(use), "failed": failed, "typical": TYPICAL, "median": st.median(use),
                       "rule": f"min({HIGH}, {NONE} + {EACH} x facts given)", "facts": [k for k in FACTS if k != SHOWN_ONLY], "given_by": dict(c.most_common())},
              "companies": rows}
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=1))
    tmp.replace(target)
    print(f"\nN.3 worker disclosure: {len(use)} measured of {len(rows)}; reports read now {read_now}; not read tonight {len(failed)}")
    print(f"   {dict(C.Counter(r['status'] for r in rows.values()))}")
    print(f"   facts given per company: {dict(sorted(C.Counter(use).items()))}; median {st.median(use):g} (the scale is built on {TYPICAL})")
    print(f"   {dict(c.most_common())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
