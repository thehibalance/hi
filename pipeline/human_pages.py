#!/usr/bin/env python3
"""The data behind HUMAN Decline, HUMAN Heartbeat and HUMAN Wave, rebuilt on measured facts. Decided by Aaron 2026-12-25.

    python3 human_pages.py [data/scores/all_scores.json]      # writes ../human_pages/*.json beside the scores folder

publish_coverage.py runs it every night after the reasons are added. Only graded companies (2+ measured signals) are used.
It replaces the versions withheld on 2026-12-09, which counted news keywords, 8-K filings and unmeasured 50s.

  decline.json    companies with warning signs on record. A warning sign is a measured signal at 35 or lower (on worker pay
                  and workers for sales that is half the industry's typical figure or worse), or any late SEC report or
                  restatement in the last three years. Saying little about its workers (N.3) is not a warning sign. Most signs
                  first, then the lowest score.
  heartbeat.json  what happened, newest first: late SEC reports and restatements filed in the last 365 days, and every score
                  that moved by 3 points or more since the night before, with the signals that moved it. Moves are
                  recorded from the first night this runs and kept for 90 days; a change of scoring rules is not a move.
  contracts.json  companies awarded $100 million or more in federal contracts in the last 12 months that also have a low mark
                  (under 47.5) on injuries, worker pay, greenhouse gases, toxic releases or taxes paid. Largest contracts first.
                  The contracts are shown, not scored.
  wave.json       facts by industry (8+ graded companies): median worker pay, CEO pay ratio and sales per worker, the
                  injury rate against the expected one, and how many companies filed late or restated.
"""
import json
import statistics as st
import sys
from datetime import date, timedelta
from pathlib import Path

CONTRACT_MIN = 100_000_000
WARN, GROUP_MIN, FACT_MIN, MOVE = 35, 8, 5, 3
# Change this date with any scoring rule that the spec version does not show: that night's moves are ours, not the companies'.
RULES = "2026-12-28"     # 12-26: worker pay compared from 5 companies up. 12-26b: N.3 worker disclosure added. c: M.3 taxes paid
HERE = Path(__file__).resolve().parent


def _load(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _signals(r):
    v = {k: x for d in (r.get("genome") or {}).values() for k, x in (d.get("scores") or {}).items()}
    return {k: v[k] for k in r.get("measured_subsignals") or [] if k in v}


def decline(rows):
    out = []
    for r in rows:
        signs = [x for x in r.get("reasons") or [] if x["score"] is not None and x["signal"] != "N.3" and (x["score"] <= WARN or x["signal"] == "N.5")]
        if signs:
            out.append({"company": r["company"], "ticker": r.get("ticker"), "composite": r["composite"], "industry_group": r.get("industry_group"),
                        "signs": len(signs), "measured": r.get("measured_count"),
                        "facts": [{k: x[k] for k in ("signal", "name", "score", "text", "source", "url")} for x in signs]})
    out.sort(key=lambda x: (-x["signs"], x["composite"], x["company"]))
    return {"rule": f"A measured signal at {WARN} or lower, or a late SEC report or restatement in the last three years. How much a company says about its workers (N.3) is not one.",
            "graded": len(rows), "with_signs": len(out), "by_signs": {str(n): sum(x["signs"] == n for x in out) for n in sorted({x["signs"] for x in out}, reverse=True)},
            "companies": out}


def credits(rows):
    """HUMAN Money, second list: companies whose own report shows $100 million or more a year in tax credits, or hand-read
    government support, next to the income tax they paid. Largest first."""
    gov = HERE / "data" / "gov"
    tc = _load(gov / "tax_credits.json").get("companies") or {}
    su = _load(gov / "government_support_reviewed.json").get("companies") or {}
    out = []
    for r in rows:
        why = {x["signal"]: x for x in r.get("reasons") or []}
        got = [why[k] for k in ("SUPP", "TAXC") if k in why]
        amount = max([sum((tc.get(r.get("ticker")) or {}).get("credits", {}).values()) if "TAXC" in why else 0, su[r["ticker"]]["amount"] if "SUPP" in why else 0])
        if amount >= CONTRACT_MIN:
            out.append({"company": r["company"], "ticker": r["ticker"], "composite": r["composite"], "industry_group": r.get("industry_group"), "amount": amount,
                        "facts": [{k: x[k] for k in ("signal", "name", "score", "text", "source", "url")} for x in got + ([why["M.3"]] if "M.3" in why else [])]})
    out.sort(key=lambda x: -x["amount"])
    return out


def money(rows, gov):
    """HUMAN Money as one list (2026-12-29): every graded company with $100 million or more a year in federal contracts, or in tax credits
    and support. The two amounts stay apart: a contract is payment for work, a credit lowers a tax bill. Largest first."""
    by, cr = gov.get("companies") or {}, {x["ticker"]: x for x in credits(rows)}
    keep, out = ("signal", "name", "score", "text", "source", "url"), []
    for r in rows:
        why = {x["signal"]: x for x in r.get("reasons") or []}
        c = (by.get(r.get("ticker")) or {}).get("contracts", 0)
        c = c if c >= CONTRACT_MIN and "GOV" in why else 0
        t = cr.get(r.get("ticker"))
        if not (c or t):
            continue
        got = [why[k] for k in ("SUPP", "TAXC", "M.3") if t and k in why]
        got += [why[k] for k in ("U.2", "U.6", "A.1", "A.3", "M.3") if k in why and why[k]["score"] < 47.5 and why[k] not in got]
        out.append({"company": r["company"], "ticker": r["ticker"], "composite": r["composite"], "industry_group": r.get("industry_group"),
                    "contracts": c, "contract_text": why["GOV"]["text"].split(" Contracts are payment")[0] if c else None, "contract_url": why["GOV"]["url"] if c else None,
                    "credits": t["amount"] if t else 0, "facts": [{k: x[k] for k in keep} for x in got]})
    out.sort(key=lambda x: -(x["contracts"] + x["credits"]))
    return out


def contracts(rows, gov):
    by, of = gov.get("companies") or {}, {"U.2", "U.6", "A.1", "A.3", "M.3"}
    checked = [r for r in rows if (by.get(r.get("ticker")) or {}).get("contracts", 0) >= CONTRACT_MIN]
    out = []
    for r in checked:
        g = next((x for x in r.get("reasons") or [] if x["signal"] == "GOV"), None)
        low = [x for x in r.get("reasons") or [] if x["signal"] in of and x["score"] < 47.5]
        if g and low:
            out.append({"company": r["company"], "ticker": r["ticker"], "composite": r["composite"], "industry_group": r.get("industry_group"), "contracts": by[r["ticker"]]["contracts"],
                        "contract_text": g["text"].split(" Contracts are payment")[0], "url": g["url"], "facts": [{k: x[k] for k in ("signal", "name", "score", "text", "source", "url")} for x in low]})
    out.sort(key=lambda x: -x["contracts"])
    return {"money": money(rows, gov), "credits": credits(rows), "rule": f"Graded companies awarded ${CONTRACT_MIN // 10**6} million or more in federal contracts in 12 months, with a measured signal under 47.5 on injuries, worker pay, greenhouse gases, toxic releases or taxes paid.",
            "read": (gov.get("meta") or {}).get("read"), "checked": len(checked), "checked_total": sum(by[r["ticker"]]["contracts"] for r in checked), "companies": out}


def heartbeat(rows, n5, state, today):
    by = {r.get("ticker"): r for r in rows if r.get("ticker")}
    since = str(today - timedelta(days=365))
    kinds = {"10-K": "annual report", "20-F": "annual report", "10-Q": "quarterly report"}
    ev = []
    for t, x in (n5.get("companies") or {}).items():
        r = by.get(t)
        if not r:
            continue
        link = lambda acc: f"https://www.sec.gov/Archives/edgar/data/{x['cik']}/{acc.replace('-', '')}/"
        for y in x.get("restatements") or []:
            if y["filed"] >= since:
                ev.append({"date": y["filed"], "kind": "restatement", "company": r["company"], "ticker": t, "composite": r["composite"],
                           "text": "Told the SEC that earlier financial statements should no longer be relied on.", "source": "SEC filing", "url": link(y["accession"])})
        for y in x.get("late_reports") or []:
            if (y["filed"] or y["notice"]) >= since:
                ev.append({"date": y["filed"] or y["notice"], "kind": "late report", "company": r["company"], "ticker": t, "composite": r["composite"],
                           "text": f"Filed its {kinds[y['form']]} for the period ending {y['period']} {y['days_late']} day{'s' if y['days_late'] != 1 else ''} after the SEC deadline.",
                           "source": "SEC filing", "url": link(y["accession"])})
    spec = f"{next((r.get('spec_version') for r in rows if r.get('spec_version')), None)} rules {RULES}"
    now = {r["ticker"]: {"c": r["composite"], "s": _signals(r)} for r in rows if r.get("ticker")}
    names = {x["signal"]: x["name"] for r in rows for x in r.get("reasons") or []}
    moves = [m for m in state.get("moves") or [] if m["date"] >= str(today - timedelta(days=90)) and m["date"] != str(today)]
    if state.get("spec") == spec and state.get("built") and state["built"] != str(today):
        for t, x in now.items():
            p = state["last"].get(t)
            if not p or abs(x["c"] - p["c"]) < MOVE:
                continue
            why = []
            for k in sorted(set(x["s"]) | set(p["s"])):
                a, b = p["s"].get(k), x["s"].get(k)
                n = names.get(k, k)
                if a is None:
                    why.append(f"{n} is now measured ({b:g})")
                elif b is None:
                    why.append(f"{n} is no longer measured (was {a:g})")
                elif abs(b - a) >= 1:
                    why.append(f"{n} {a:g} to {b:g}")
            moves.append({"date": str(today), "kind": "score moved", "company": by[t]["company"], "ticker": t, "composite": x["c"], "from": p["c"], "to": x["c"],
                          "text": f"Score moved from {p['c']} to {x['c']}" + (": " + "; ".join(why) if why else "") + ".", "source": "HI Grade nightly", "url": None})
    elif state.get("built") == str(today):              # a second run on the same day compares with the same night before
        moves = [m for m in state.get("moves") or []]
        now, spec = state.get("last") or now, state.get("spec") or spec
    first = state.get("first") or str(today)
    allv = sorted(ev + moves, key=lambda e: (e["date"], e["company"]), reverse=True)
    return ({"events": allv, "count": len(allv), "last_30_days": sum(e["date"] >= str(today - timedelta(days=30)) for e in allv), "score_moves_since": first},
            {"built": str(today), "first": first, "spec": spec, "last": now, "moves": moves})


def wave(rows, osha):
    groups, out = {}, []
    for r in rows:
        if r.get("industry_group"):
            groups.setdefault(r["industry_group"], []).append(r)
    med = lambda v: round(st.median(v), 2) if len(v) >= FACT_MIN else None
    for g, rs in groups.items():
        if len(rs) < GROUP_MIN:
            continue
        pay = [r["worker_pay"] for r in rs if r.get("worker_pay")]
        inj = [osha[r["ticker"]]["ratio"] for r in rs if "U.2" in (r.get("measured_subsignals") or []) and r.get("ticker") in osha]
        rpe = [r["key_signals"]["revenue_per_employee"] for r in rs if "H.1" in (r.get("measured_subsignals") or [])]
        out.append({"industry_group": g, "graded": len(rs), "median_score": round(st.median(r["composite"] for r in rs), 1),
                    "worker_pay": med([p["median_worker_pay"] for p in pay]), "ceo_pay_ratio": med([p["ceo_pay_ratio"] for p in pay]), "pay_n": len(pay),
                    "injury_ratio": med(inj), "injury_n": len(inj), "sales_per_worker": med(rpe), "sales_n": len(rpe),
                    "late_or_restated": sum("N.5" in (r.get("measured_subsignals") or []) for r in rs)})
    out.sort(key=lambda x: (x["worker_pay"] is None, x["worker_pay"] or 0))
    return {"industries": out, "min_companies": GROUP_MIN, "min_per_fact": FACT_MIN}


def build(rows, folder, today=None):
    today = today or date.today()
    graded = [r for r in rows if isinstance(r, dict) and r.get("graded") and "measured_subsignals" in r]
    if len(graded) < 100:
        raise ValueError(f"only {len(graded)} graded companies")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    gov = HERE / "data" / "gov"
    hb, state = heartbeat(graded, _load(gov / "sec_filing_n5.json"), _load(folder / "state.json"), today)
    pages = {"decline": decline(graded), "heartbeat": hb, "wave": wave(graded, _load(gov / "osha_ita_u2_2024.json").get("companies") or {}),
             "contracts": contracts(graded, _load(gov / "public_money.json")), "state": state}
    for name, d in pages.items():
        if name != "state":
            d["updated"] = str(today)
        tmp = folder / f"{name}.tmp"
        tmp.write_text(json.dumps(d, indent=None if name == "state" else 1))
        tmp.replace(folder / f"{name}.json")
    return pages


if __name__ == "__main__":
    p = Path(sys.argv[1] if len(sys.argv) > 1 else "data/scores/all_scores.json")
    rows = json.load(open(p))
    if not any(r.get("reasons") for r in rows):             # scores published before the reasons existed
        import reasons
        reasons.add_reasons(rows)
    d = build(rows, p.resolve().parent.parent / "human_pages")
    print(f"decline: {d['decline']['with_signs']} companies with a warning sign {d['decline']['by_signs']}; heartbeat: {d['heartbeat']['count']} events; wave: {len(d['wave']['industries'])} industries")
