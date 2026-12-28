#!/usr/bin/env python3
"""Why this score: the facts behind each measured signal, and the arithmetic of the composite. Decided by Aaron 2026-12-25.

    python3 reasons.py [data/scores/all_scores.json] [TICKER ...]      # print them; writes nothing

publish_coverage.py calls add_reasons(rows) every night, so each row carries:
  reasons      [{signal, name, score, effect, text, source, url}], strongest first
               effect: "raises" (over 52.5), "lowers" (under 47.5), "near 50", or "not scored" for the CEO pay ratio
  score_math   the composite written out from the published dimensions, e.g. "(H 36 + U 44 + 50) / 3 = 43"

Fixed sentences filled with the numbers the engine scored. No adjectives, no judgement, no language model: the same data
always gives the same words. A signal whose data cannot be found here, or whose numbers do not reproduce its score, gets
no sentence rather than a guess.
"""
import json
import math
import re
import sys
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = {"H.1": "Workers for its sales", "U.1": "Complaint relief", "U.2": "Worker injuries", "U.6": "Worker pay", "M.1": "Complaint volume",
         "M.2": "Data breaches", "M.3": "Taxes paid", "A.1": "Greenhouse gases", "A.3": "Toxic releases", "N.3": "Worker facts shared", "N.5": "SEC filing record"}
# Read by hand: filings where the reported figure alone would mislead. Key: the filing's number in its address.
CEO_READ = {
    # Rivian, proxy filed 2026-04-27, read 2026-12-28: salary 1,115,385; stock 26,640,700; options 373,461,570; bonus 1,015,001; other 406,424
    "000187417826000023": "On paper, $402.6 million for 2025, or 4,458 times its median worker's pay. Its CEO did not take that home: $373.5 million of it is the estimated value of stock options, "
                          "nearly all from an award that pays only if the company meets share price, profit or cash goals. The lowest share price goal is $40. His salary was $1.1 million. Not scored.",
    # Tesla, proxy of 2026-10-19 (and 10-K/A): stock awards only; 26,060,160,000 forfeited April 2026; realized pay table: 0
    "000110465926116700": "Its CEO received $0 in 2025, by the company's own count. The SEC figure is $158.4 billion, all of it stock counted as if every goal is met. "
                          "$26.1 billion of that was given up in April 2026, and none of the rest had been earned when the company filed. Not scored.",
}
DIMS = {"H": "Human Consciousness", "U": "Understanding & Empathy", "M": "Moral & Ethical Conduct", "A": "Alive & Environmental", "N": "Natural Transparency"}


def _load(name):
    try:
        with open(HERE / "data" / name) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _n(x):
    """A number for a sentence: 1,234 / 12.3 / 0.45"""
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:,.1f}" if abs(x) >= 1 else f"{x:.2g}"


def _money(x):
    return f"${x:,.0f}"


def _than(ratio, thing, base):
    """'77% more pay than X' / '2.4 times the pay of X' / '49% less pay than X'. thing is (more, less, times)."""
    more, less, times = thing
    pct = round(abs(ratio - 1) * 100)
    if pct < 3:
        return f"about the same as {base}"
    if ratio >= 2:
        return f"{_n(ratio)} {times} {base}"
    return f"{pct}% {more if ratio > 1 else less} {base}"


def _date(iso):
    y, m, d = (int(v) for v in iso.split("-"))
    return f"{'January February March April May June July August September October November December'.split()[m - 1]} {d}, {y}"


class Facts:
    """The nightly's data files, read once."""

    def __init__(self):
        import scoring_engine as se
        self.se = se
        self.osha = _load("gov/osha_ita_u2_2024.json").get("companies") or {}
        self.pay = _load("gov/worker_pay.json").get("companies") or {}
        self.n5 = _load("gov/sec_filing_n5.json").get("companies") or {}
        d = _load("gov/worker_facts.json")
        self.facts, self.fact_names, self.typical = d.get("companies") or {}, (d.get("meta") or {}).get("facts") or [], (d.get("meta") or {}).get("typical")
        self.tax = _load("gov/taxes_paid.json").get("companies") or {}
        d = _load("gov/public_money.json")
        self.gov, self.gov_read = d.get("companies") or {}, (d.get("meta") or {}).get("read")
        self.credits = _load("gov/tax_credits.json").get("companies") or {}
        self.support = _load("gov/government_support_reviewed.json").get("companies") or {}
        self.alive = _load("gov/alive_facts.json").get("companies") or {}
        self.people = _load("gov/people_ai.json").get("companies") or {}
        d = _load("gov/job_cuts_reviewed.json")
        self.cuts, self.said = {}, d.get("reports") or {}
        for x in (d.get("notices") or {}).values():
            if x.get("said"):
                self.cuts.setdefault(x["ticker"], []).append(x)
        self.a1 = _load("gov/ghgrp_a1.json")
        self.a3 = _load("gov/tri_a3.json")
        ss = _load("subsignals/all_subsignals.json")
        self.ss = ss if isinstance(ss, dict) else {r.get("ticker"): r for r in ss if isinstance(r, dict)}


def _peer(code, group):
    return "the typical company we measure" if code in (None, "_all") or str(code).endswith("*") else f"the typical company in its industry ({group})"


def _h1(t, row, f, score):
    rpe = (row.get("key_signals") or {}).get("revenue_per_employee")
    code, med = f.se._ff30_median_for(row.get("sic"))
    if code and f.se._FF30_MEDIANS.get(code, (0, 0))[1] < f.se.H1_MIN_GROUP:
        code = "_all"                                       # too few in the industry: the number is the all-company median
    if not rpe or not med or abs(f.se._rpe_score(med, rpe) - score) > 0.11:
        return None
    text = f"It has {_than(med / rpe, ('more workers per dollar of sales than', 'fewer workers per dollar of sales than', 'times the workers per dollar of sales of'), _peer(code, row.get('industry_group')))}: "
    text = text.replace("It has about the same as", "Its workers per dollar of sales are about the same as")
    cik = (f.n5.get(t) or {}).get("cik")
    w = f.se._load_worker_counts().get(t) or {}
    text += f"{_money(rpe)} in sales per worker, against {_money(med)}." + (f" Its report counts {_n(w['n'])} workers." if w.get("n") else "")
    if w.get("url"):
        return text, "SEC annual report", w["url"]
    return text, "SEC annual report", \
        f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K" if cik else "https://www.sec.gov/edgar/search/"


def _u2(t, row, f, score):
    r = f.osha.get(t) or {}
    if r.get("score") != score or not r.get("expected_dart_rate"):
        return None
    how = _than(r["ratio"], ("above", "below", "times"), "the rate expected for its type of work and size of site")
    how = "about at the rate expected for its type of work and size of site" if how.startswith("about") else how
    n, us, all_ = r.get("establishments") or 0, r.get("osha_us_employees") or 0, (f.se._load_worker_counts().get(t) or {}).get("n") or r.get("headcount") or 0
    cover = f" That covers {n:,} US site{'s' if n != 1 else ''} with {_n(us)} workers" + (f", out of {_n(all_)} worldwide." if us <= 0.9 * all_ else ".") if n and us else ""
    if r["ratio"] < 1 and score > 50:
        cover += " Low rates score 60 at most, because they can also mean injuries went unreported."
    return (f"Injuries and illnesses that kept workers off the job or on lighter duty were {how}: {r['dart_rate']:.1f} per 100 full-time workers at its US sites in 2024, "
            f"against {r['expected_dart_rate']:.1f}." + cover, "OSHA Form 300A, 2024", "https://www.osha.gov/Establishment-Specific-Injury-and-Illness-Data")


def _u6(t, row, f, score):
    w = row.get("worker_pay") or {}
    pay, ref = w.get("median_worker_pay"), w.get("industry_median_worker_pay")
    if not pay or not ref or abs(max(20, min(80, 50 + 15 * math.log2(pay / ref))) - score) > 0.11:
        return None
    base = "the typical company we measure" if w.get("compared_with") == "all companies" else f"the typical company in its industry ({row.get('industry_group')})"
    how = _than(pay / ref, ("more than at", "less than at", "times the pay at"), base)
    return f"Its median worker makes {_money(pay)}, {how}: {_money(ref)}. Part-time and overseas workers are counted.", "SEC proxy statement", w.get("url")


def _cfpb(t, f):
    return ((f.ss.get(t) or {}).get("cfpb") or {}).get("raw") or {}


def _cfpb_url(raw):
    names = raw.get("cfpb_names") or []
    return "https://www.consumerfinance.gov/data-research/consumer-complaints/search/" + ("?" + urllib.parse.urlencode([("company", n) for n in names]) if names else "")


def _u1(t, row, f, score):
    raw = _cfpb(t, f)
    d = (raw.get("disclosure") or {}).get("relief_vs_benchmark_pts")
    if d is None or raw.get("U.1") != score or raw.get("u1_source") != "benchmark":
        return None
    how = "about as often as" if abs(d) < 1 else f"{abs(d):.0f} percentage points {'more' if d > 0 else 'less'} often than"
    return (f"When customers complain to the CFPB, it gives them relief {how} the average for the same products "
            f"({raw['disclosure']['benchmarked_complaints']:,} complaints compared).", "CFPB complaint database", _cfpb_url(raw))


def _m1(t, row, f, score):
    raw = _cfpb(t, f)
    if raw.get("M.1") != score or not raw.get("per_10k_emp"):
        return None
    return (f"The CFPB received {raw['total_complaints_3yr']:,} complaints about it since {_date(raw['since'])}, or {_n(raw['per_10k_emp'])} for every 10,000 workers.",
            "CFPB complaint database", _cfpb_url(raw))


def _m2(t, row, f, score):
    h = (f.ss.get(t) or {}).get("hibp")
    if f.se._hibp_m2(h, t) != score:
        return None
    b = {}
    for x in ((h or {}).get("raw") or {}).get("breaches") or []:
        d, n = str(x.get("date") or "")[:10], int(x.get("pwn_count") or 0)
        if d and n > b.get(d, 0):
            b[d] = n
    if not b:
        return None
    parts = [f"{n:,} accounts in {d[:4]}" for d, n in sorted(b.items(), reverse=True)]
    return (f"Data breaches on record: {'; '.join(parts[:4])}{f'; and {len(parts) - 4} more' if len(parts) > 4 else ''}. Older breaches count less.",
            "Have I Been Pwned", "https://haveibeenpwned.com/PwnedWebsites")


def _epa(data, t, row, score, key, what, unit, amount, per, url, label):
    r = (data.get("companies") or {}).get(t) or {}
    if r.get(key) is None or abs(r[key] - score) > 0.11 or not r.get("reference"):
        return None
    group = "the typical reporting company in its industry" if r.get("reference_group") == r.get("industry_group_code") else "the typical reporting company we measure"
    sites = f"{r['facilities']:,} US site{'s' if r['facilities'] != 1 else ''}"
    return (f"{sites} reported {r[amount]:,.0f} {unit} {what} in {(data.get('meta') or {}).get('data_year') or data.get('data_year')}. For its sales, that is "
            f"{_than(r[per] / r['reference'], ('more than', 'less than', 'times'), group)}.", label, url)


def _epa_shown(data, t, what, unit, amount, per, url, label, sig, name):
    """A company at or below its reference: EPA sees only some US sites, so A.1 and A.3 only lower a score (decided 2026-12-11
    and 2026-12-16). The figures are shown and not scored (2026-12-26)."""
    r = (data.get("companies") or {}).get(t) or {}
    if not str(r.get("status")).startswith("at or below") or not r.get("reference") or not r.get(amount):
        return None
    group = "the typical reporting company in its industry" if r.get("reference_group") == r.get("industry_group_code") else "the typical reporting company we measure"
    ratio, n = r[per] / r["reference"], r["facilities"]
    how = f"under 1% of {group}" if ratio < 0.01 else _than(ratio, ("more than", "less than", "times"), group)
    year = (data.get("meta") or {}).get("data_year") or data.get("data_year")
    return {"signal": sig, "name": name, "score": None, "effect": "not scored", "source": label, "url": url,
            "text": f"{n:,} US site{'s' if n != 1 else ''} reported {r[amount]:,.0f} {unit} {what} in {year}. For its sales, that is {how}. "
                    "Only some US sites have to report, so this is shown and not scored."}


def _n5(t, row, f, score):
    r = f.n5.get(t) or {}
    if r.get("n5") != score:
        return None
    parts, url = [], None
    link = lambda acc: f"https://www.sec.gov/Archives/edgar/data/{r['cik']}/{acc.replace('-', '')}/"
    for x in r.get("restatements") or []:
        parts.append(f"on {_date(x['filed'])} it told the SEC that earlier financial statements should no longer be relied on")
        url = url or link(x["accession"])
    late = r.get("late_reports") or []
    if late:
        kinds = {"10-K": "annual report", "20-F": "annual report", "10-Q": "quarterly report"}
        if len(late) == 1:
            x = late[0]
            parts.append(f"its {kinds[x['form']]} for the period ending {_date(x['period'])} was filed {x['days_late']:,} day{'s' if x['days_late'] != 1 else ''} after the SEC deadline")
        else:
            parts.append(f"{len(late)} reports were filed after the SEC deadline, by {min(x['days_late'] for x in late):,} to {max(x['days_late'] for x in late):,} days")
        url = url or link(late[0]["accession"])
    if not parts:
        return None
    s = "; ".join(parts)
    return f"In the last three years, {s}.", "SEC filings", url


def _big(x):
    x = abs(x)
    return f"${x / 1e9:,.1f} billion" if x >= 1e9 else f"${x / 1e6:,.0f} million" if x >= 1e6 else f"${x:,.0f}"


def _m3(t, row, f, score):
    r = f.tax.get(t) or {}
    if not r.get("measured") or r.get("m3") != score:
        return None
    ys, d = sorted(r["by"]), lambda x: f"-${abs(round(100 * x))}" if round(100 * x) < 0 else f"${round(100 * x)}"
    span = f"From {ys[0]} to {ys[-1]}" + ("" if len(ys) == int(ys[-1]) - int(ys[0]) + 1 else f", in the {len(ys)} years with both figures,")
    if r["paid"] < 0:
        text = f"{span} it got {_big(r['paid'])} more back in income tax than it paid, on {_big(r['profit'])} of profit. "
    else:
        text = f"{span} it paid {_big(r['paid'])} in income tax on {_big(r['profit'])} of profit: {d(r['rate'])} of every $100. "
    who = f"company in its industry ({row.get('industry_group')})" if r["compared_with"] == "industry" else "company we measure"
    text += f"The typical {who} pays {d(r['industry_median'])}, and the federal rate is $21; it is compared with the lower of the two."
    if score >= 60:
        text += " High rates score 60 at most, because they mostly come from accounting write-downs."
    return text, "SEC annual reports", f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={r['cik']}&type=10-K"


def credits_text(r):
    kinds = {"research": "for research", "investment": "for investment", "energy": "for energy", "other": "of other kinds"}
    parts = [f"{_big(v)} {kinds[k]}" for k, v in sorted(r["credits"].items(), key=lambda z: -z[1])]
    return (f"Its annual report for the year to {_date(r['end'])} shows tax credits of {_join(parts)}. They lower its income tax, now or in later years. "
            "Any company that qualifies can claim them. Shown as a fact, not scored.")


def current_support(f, t):
    """A hand-read entry, until 18 months after its period ends"""
    r = f.support.get(t)
    return r if r and r["end"] >= str(date.today() - timedelta(days=550)) else None


def _change(now, before, more, less):
    pct = round(100 * (now / before - 1))
    return f"{abs(pct)}% {more if pct > 0 else less}" if pct else "about the same"


def _quote(s):
    return f"\u201c{s}\u201d" + ("" if s.endswith(".") else ".")


def people_and_ai(row, f, t):
    """What the company did with its people, in its own filings: shown first and never scored (2026-12-28).
    A company's claim about AI is shown word for word next to what it did. No label is put on it."""
    out, since = [], str(date.today() - timedelta(days=730))
    add = lambda sig, name, text, url, source: out.append({"signal": sig, "group": "People and AI", "name": name, "score": None, "effect": "not scored",
                                                           "text": text + " Shown as a fact, not scored.", "source": source, "url": url})
    p, w = f.people.get(t) or {}, f.se._load_worker_counts().get(t) or {}
    b = w.get("before")
    if w.get("n") and b and w["as_of"] >= str(date.today() - timedelta(days=550)):
        text = f"Its annual report for the year to {_date(w['as_of'])} counts {_n(w['n'])} workers, against {_n(b['n'])} the year before ({_change(w['n'], b['n'], 'more', 'fewer')})."
        s = p.get("sales")
        if s and abs((date.fromisoformat(s["end"]) - date.fromisoformat(w["as_of"])).days) <= 10:
            c = _change(s["now"], s["before"], "up", "down")
            text += " Its sales stayed about the same." if c == "about the same" else f" Its sales went {c.split()[1]} {c.split()[0]}."
        add("JOBS", "Workers, this year and last", text + " Buying or selling a business also changes the count.", w["url"], "SEC annual report")
    seen = [x for x in f.cuts.get(t) or [] if x["filed"] >= since]
    new = [x for x in p.get("new_cuts") or [] if x["filed"] >= since]
    both = sorted(seen + new, key=lambda x: x["filed"], reverse=True)[:3]
    if both:
        text = " ".join(f"On {_date(x['filed'])} it told the SEC it {x['said']}." if x.get("said") else
                        f"On {_date(x['filed'])} it filed a restructuring notice with the SEC. We have not read it by hand yet." for x in both)
        add("CUTS", "Job cuts and restructuring", text, both[0]["url"], "SEC notice (8-K)")
    q = next((x for x in sorted(seen, key=lambda x: x["filed"], reverse=True) if x.get("quote")), None)
    r = f.said.get(t)
    if q:
        add("AIW", "What it said about AI", f"In its notice of {_date(q['filed'])} it wrote: {_quote(q['quote'])} These are its own words.", q["url"], "SEC notice (8-K)")
    elif r and r["period"] >= str(date.today() - timedelta(days=550)):
        add("AIW", "What it said about AI", f"In its annual report for the year to {_date(r['period'])} it wrote: {_quote(r['quote'])} These are its own words.", r["url"], "SEC annual report")
    s = p.get("buybacks")
    if s and s["val"] >= 1e6 and s["end"] >= str(date.today() - timedelta(days=550)):
        spent = s["val"]
        text = f"It spent {_big(spent)} buying back its own stock in the year to {_date(s['end'])}"
        if w.get("n") and abs((date.fromisoformat(s["end"]) - date.fromisoformat(w["as_of"])).days) <= 10:
            each = spent / w["n"]
            text += f", equal to about {_money(float(f'{each:.2g}'))} for each worker"
        cik = next((m.group(1) for m in [re.search(r"/data/(\d+)/", (w.get("url") or (f.facts.get(t) or {}).get("url") or ""))] if m), None)
        add("BUYB", "Stock buybacks", text + ". This can include shares held back to pay the tax on workers' stock.",
            w.get("url") or (f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K" if cik else "https://www.sec.gov/edgar/search/"), "SEC annual report")
    return out


LAWS = {"CAA": "the Clean Air Act", "CWA": "the Clean Water Act", "RCRA": "the hazardous waste law", "TSCA": "the toxic substances law", "FIFRA": "the pesticide law",
        "EPCRA": "the law on reporting chemicals", "CERCLA": "the Superfund law", "SDWA": "the Safe Drinking Water Act"}


def _sum(x):
    """$9.6 million / $233,500"""
    return f"${x / 1e9:.1f} billion".replace(".0 b", " b") if x >= 1e9 else f"${x / 1e6:.1f} million".replace(".0 m", " m") if x >= 999500 else _money(x)


def alive(f, t):
    """Environmental records shown and never scored (2026-12-28): toxic waste recycled, EPA fines, cleanup money, gifts to nature and animals.
    alive_facts.json was matched and read by hand. A company that is not in a record gets no line: not found is not a clean record."""
    d, out, old = f.alive.get(t) or {}, [], str(date.today() - timedelta(days=915))
    add = lambda sig, name, text, url, source: out.append({"signal": sig, "name": name, "score": None, "effect": "not scored", "text": text + " Shown as a fact, not scored.", "source": source, "url": url})
    w = d.get("waste")
    if w and w["year"] >= date.today().year - 3:
        p = lambda k: "over 99%" if 0.995 <= w[k] / w["lb"] < 1 else "under 1%" if 0 < w[k] / w["lb"] < 0.005 else f"{100 * w[k] / w['lb']:.0f}%"
        add("WASTE", "Toxic waste", f"Its US sites reported handling {_n(w['lb'])} pounds of listed toxic chemicals as waste in {w['year']}: {p('recycled')} recycled or sent to be recycled, "
            f"{p('energy')} burned for energy, {p('treated')} treated, and {p('released')} released or disposed of.", "https://www.epa.gov/toxics-release-inventory-tri-program", f"EPA Toxics Release Inventory, {w['year']}")
    c = d.get("cases")
    if c:
        b, one = c["biggest"], c["n"] == 1
        law = lambda x: f" under {LAWS[x]}" if x in LAWS else ""
        text = f"Since {_date(c['since'])} the EPA has settled at least {c['n']} case{' with a fine' if one else 's with fines'} that name{'s' if one else ''} it or a company it owns. "
        text += f"The fine was {_sum(c['fines'])}, on {_date(b['date'])},{law(b['law'])}." if one else f"The fines come to {_sum(c['fines'])}. The largest was {_sum(b['fine'])}, on {_date(b['date'])},{law(b['law'])}."
        add("FINES", "EPA fines", text.replace(",.", ".") + " A settlement is not always an admission of fault.", f"https://echo.epa.gov/enforcement-case-report?id={b['id']}", "EPA enforcement records")
    m = d.get("cleanup")
    if m and m["end"] >= str(date.today() - timedelta(days=550)):
        add("CLEAN", "Money set aside for cleanup", f"On {_date(m['end'])} its books held {_sum(m['val'])} for cleaning up pollution it expects to pay for, often at old sites.", m["url"], "SEC filing")
    g = d.get("giving")
    if g and g["end"] >= old:
        n = g["foundations"]
        text = f"The tax return{'s' if len(n) > 1 else ''} of {_join([x[0].lower() + x[1:] for x in n])} for the year to {_date(g['end'])} list{'' if len(n) > 1 else 's'} at least {_sum(g['nature'])} in gifts to environmental and animal groups, out of {_sum(g['all'])} in all gifts."
        if g["top"]:
            text += " Largest: " + _join([f"{a} ({_sum(v)})" for a, v in g["top"]]) + "."
        add("GIFTS", "Gifts to nature and animals", text + " This can include gifts that match workers' own. Gifts do not cancel out pollution or fines.",
            f"https://projects.propublica.org/nonprofits/organizations/{int(g['eins'][0])}", "Foundation tax return (IRS 990-PF)")
    return out


def sales_share(row, amount):
    """', equal to about 74% of its yearly sales', only where H.1 has checked the sales figure and the share is 1% or more"""
    k = row.get("key_signals") or {}
    rpe, n = k.get("revenue_per_employee"), k.get("headcount")
    if "H.1" not in (row.get("measured_subsignals") or []) or not rpe or not isinstance(n, (int, float)) or not n:
        return ""
    pct = round(100 * amount / (rpe * n))
    return f", equal to about {pct}% of its yearly sales" if 1 <= pct <= 100 else ""


def _join(v):
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " and " + v[-1]


def _n3(t, row, f, score):
    r = f.facts.get(t) or {}
    if not r.get("measured") or r.get("n3") != score or not f.fact_names:
        return None
    yes = [k for k in f.fact_names if k in r["facts"]]
    no = [k for k in f.fact_names if k not in r["facts"]]
    if len(yes) != r["count"]:
        return None
    text = f"Its latest annual report gives {len(yes) or 'none'} of the {len(f.fact_names)} worker facts we look for" + (f": {_join(yes)}. " if yes else ". ")
    text += f"The typical company gives {f.typical}. " + (f"Not found: {_join(no)}. " if no else "")
    return text + "This scores whether it says so, not whether the number is good.", "SEC annual report", r["url"]


def _signal(k, t, row, f, score):
    if k == "A.1":
        return _epa(f.a1, t, row, score, "a1", "of greenhouse gases (CO2 equivalent)", "metric tons", "tco2e", "intensity_t_per_musd",
                    "https://www.epa.gov/ghgreporting/data-sets", "EPA Greenhouse Gas Reporting Program")
    if k == "A.3":
        return _epa(f.a3, t, row, score, "a3", "of listed toxic chemicals released on site", "pounds", "onsite_lb", "lb_per_musd",
                    "https://www.epa.gov/toxics-release-inventory-tri-program", "EPA Toxics Release Inventory")
    g = {"H.1": _h1, "U.1": _u1, "U.2": _u2, "U.6": _u6, "M.1": _m1, "M.2": _m2, "M.3": _m3, "N.3": _n3, "N.5": _n5}.get(k)
    return g(t, row, f, score) if g else None


def score_math(row):
    """The composite from the published dimensions, as the engine computes it (compute_composite, v1.17.0)."""
    used = [d for d in DIMS if any(s[0] == d for s in row.get("measured_subsignals") or [])]
    if not used:
        return None
    total = sum(row["D_" + d] for d in used) + 50
    raw = total / (len(used) + 1)
    down = int(raw) + (round(raw - int(raw), 4) >= 0.6)
    text = f"({' + '.join(f'{d} {row[chr(68) + chr(95) + d]}' for d in used)} + 50) / {len(used) + 1} = {down}"
    low = [d for d in used if row["D_" + d] < 42]
    if low and down > 50:
        text += f", held at 50 because {low[0]} is under 42"
        down = 50
    return text if down == row.get("composite") else None


def reasons(row, f):
    t = str(row.get("ticker") or "").upper()
    scores = {k: v for d in (row.get("genome") or {}).values() for k, v in (d.get("scores") or {}).items()}
    out = []
    for k in row.get("measured_subsignals") or []:
        s = scores.get(k)
        try:
            got = _signal(k, t, row, f, s)
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            got = None
        if got:
            out.append({"signal": k, "name": NAMES[k], "score": s, "effect": "raises" if s > 52.5 else "lowers" if s < 47.5 else "near 50",
                        "text": got[0], "source": got[1], "url": got[2]})
    out.sort(key=lambda r: -abs(r["score"] - 50))
    w = row.get("worker_pay") or {}
    if w.get("ceo_pay_ratio") and any(r["signal"] == "U.6" for r in out):
        x = w["ceo_pay_ratio"]
        out.append({"signal": "CEO", "name": "CEO pay", "score": None, "effect": "not scored", "source": "SEC proxy statement", "url": w.get("url"),
                    "text": CEO_READ.get(str(w.get("url")).split("/")[-2] if "/" in str(w.get("url")) else "") or
                            f"On paper, {_money(w['ceo_pay'])}, or {_n(x) if x < 100 else f'{x:,.0f}'} times its median worker's pay. This is the total the company reports to the SEC. It counts stock at its estimated value on the day it was granted, even if it is never earned, so it can be far from what the CEO took home. Not scored."})
    d = (f.facts.get(t) or {}).get("facts", {}).get("women or minorities")
    d = (d or "").strip(" \u2022")
    if len(d) > 50 and d.endswith(".") and d[0].isupper() and re.search(r"employees|workforce|associates|team members|colleagues|teammates|people", d, re.I) and any(r["signal"] == "N.3" for r in out):
        out.append({"signal": "DIV", "name": "Women and minorities", "score": None, "effect": "not scored", "source": "SEC annual report", "url": f.facts[t]["url"],
                    "text": f"Its annual report says: \u201c{d}\u201d Shown as a fact, not scored."})
    if out:
        have = set(row.get("measured_subsignals") or [])
        for x in ("A.1" not in have and _epa_shown(f.a1, t, "of greenhouse gases (CO2 equivalent)", "metric tons", "tco2e", "intensity_t_per_musd",
                                                   "https://www.epa.gov/ghgreporting/data-sets", "EPA Greenhouse Gas Reporting Program", "EPA1", "Greenhouse gases"),
                  "A.3" not in have and _epa_shown(f.a3, t, "of listed toxic chemicals released on site", "pounds", "onsite_lb", "lb_per_musd",
                                                   "https://www.epa.gov/toxics-release-inventory-tri-program", "EPA Toxics Release Inventory", "EPA3", "Toxic releases")):
            if x:
                out.append(x)
    if out:
        out += alive(f, t)
    c = f.credits.get(t)
    if c and out:
        out.append({"signal": "TAXC", "name": "Tax credits", "score": None, "effect": "not scored", "source": "SEC annual report", "url": c["url"], "text": credits_text(c)})
    c = current_support(f, t)
    if c and out:
        out.append({"signal": "SUPP", "name": c["name"], "score": None, "effect": "not scored", "source": "SEC annual report", "url": c["url"], "text": c["text"]})
    g = f.gov.get(t)
    if g and out:
        out.append({"signal": "GOV", "name": "Federal contracts", "score": None, "effect": "not scored", "source": "USAspending.gov", "url": g["url"],
                    "text": f"The federal government awarded it at least {_big(g['contracts'])} in contracts in the 12 months to {_date(f.gov_read)}{sales_share(row, g['contracts'])}. "
                            "Contracts are payment for goods and services, not aid. Shown as a fact, not scored."})
    return people_and_ai(row, f, t) + out if out else out


def add_reasons(rows):
    """Adds reasons and score_math to every engine row, in place. Returns (rows with reasons, signals without a sentence)."""
    f, n, missing = Facts(), 0, {}
    for r in rows:
        if not isinstance(r, dict) or "measured_subsignals" not in r:
            continue
        r["reasons"], r["score_math"] = reasons(r, f), score_math(r)
        n += bool(r["reasons"])
        for k in set(r["measured_subsignals"]) - {x["signal"] for x in r["reasons"]}:
            missing.setdefault(k, []).append(r.get("ticker") or r.get("company"))
    return n, missing


if __name__ == "__main__":
    a = sys.argv[1:]
    path = a.pop(0) if a and a[0].endswith(".json") else "data/scores/all_scores.json"
    rows = json.load(open(path))
    n, missing = add_reasons(rows)
    for r in rows:
        if r.get("ticker") in a:
            print(f"\n{r['company']}  {r['composite']}   {r['score_math']}")
            for x in r["reasons"]:
                print(f"   {x['effect']:10} {'' if x['score'] is None else x['score']:>5}  {x['name']}: {x['text']}\n{'':20}{x['source']}  {x['url']}")
    print(f"\nrows with reasons {n}; measured signals without a sentence: { {k: (len(v), v[:8]) for k, v in missing.items()} }; "
          f"rows whose arithmetic does not reproduce: {sum(1 for r in rows if 'reasons' in r and r['measured_subsignals'] and not r['score_math'])}")
