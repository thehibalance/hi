#!/usr/bin/env python3
"""
Consumer Consciousness Score — Patent Feature #7
Personal ethical footprint based on the companies a consumer interacts with.

Computes industry benchmarks so the extension and API can show relative positioning.
Output: data/consumer_consciousness/benchmarks.json   (served at /api/v1/consciousness and
/api/v1/consciousness/industry/<code>)

Rebuilt 2026-12-09 (DECIDED, Aaron: rebuild and schedule). The previous file was built by hand on
2026-03-19 and never again; it ranked every row, hand-typed seeds included (Patagonia was a "best option"),
grouped by the old 2-digit-SIC label (Delta Air Lines was the best "defense" company) and took the upper
middle value as the median. Now:
  - only GRADED companies count (grade_status == "graded", from publish_coverage.py), so seeds and
    companies with fewer than 2 measured signals are neither benchmarked nor recommended;
  - groups are the Fama-French 30 industry_group the engine publishes, keyed by lowercase code
    ("fin", "servs", ...), with the full name alongside;
  - median is statistics.median;
  - a group gets benchmarks and recommendations only with MIN_GROUP or more graded companies, and a
    "best_option" only when one company leads outright (ties publish best_option None, tied_at_top n);
  - it runs in the nightly after publish_coverage.py, so it is rebuilt from every night's scores.

Patent Pending · Morf Innovations LLC
"""

import collections
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

RANK_MIN = 3
MIN_GROUP = 8   # same floor as the company page's peer median (publish_coverage.PEER_MIN)


def load_rows(path="data/scores/all_scores.json"):
    p = Path(path)
    if not p.exists():
        return []
    raw = json.load(open(p))
    rows = raw if isinstance(raw, list) else (raw.get("companies") or [])
    return [r for r in rows if isinstance(r, dict) and r.get("company")]


def entry(c):
    return {
        "company": c.get("company", ""),
        "ticker": c.get("ticker", ""),
        "composite": c.get("composite"),
        "hi_grade": c.get("hi_grade", "?"),
        "coverage_label": c.get("coverage_label"),
    }


def compute_benchmarks():
    print(f"\n{'=' * 60}\n  Consumer Consciousness Score — benchmarks from graded companies\n{'=' * 60}\n")
    rows = load_rows()
    graded = [c for c in rows if c.get("grade_status") == "graded" and isinstance(c.get("composite"), (int, float))]
    if not graded:
        raise SystemExit("  no graded rows in data/scores/all_scores.json (run publish_coverage.py first) — nothing written")

    groups = collections.defaultdict(list)
    names = {}
    for c in graded:
        code = (c.get("industry_group_code") or "").lower()
        if code:
            groups[code].append(c)
            names[code] = c.get("industry_group")

    benchmarks, alternatives, small = {}, {}, {}
    for code, cs in sorted(groups.items()):
        if len(cs) < MIN_GROUP:
            small[code] = len(cs)
            continue
        comps = [c["composite"] for c in cs]
        grades = collections.Counter(c.get("hi_grade", "?") for c in cs)
        # Ranked lists need 3+ measured signals, as in human100_index.py; the averages use every graded company.
        ranked = sorted((c for c in cs if len(c.get("measured_subsignals") or []) >= RANK_MIN), key=lambda c: -c["composite"])
        if not ranked:
            small[code] = len(cs)
            continue
        benchmarks[code] = {
            "name": names[code],
            "avg": round(statistics.mean(comps), 1),
            "median": round(statistics.median(comps), 1),
            "best": max(comps),
            "worst": min(comps),
            "count": len(comps),
            "grades": dict(grades),
            "top_3": [entry(c) for c in ranked[:3]],
            "bottom_3": [entry(c) for c in ranked[::-1][:3]],
        }
        # A "best option" only when one company leads outright: with composites this close, a tie at the top
        # would otherwise recommend whichever row happens to come first in the file.
        tied = sum(1 for c in ranked if c["composite"] == ranked[0]["composite"])
        alternatives[code] = {
            "name": names[code],
            "best_option": entry(ranked[0]) if tied == 1 else None,
            "tied_at_top": tied,
            "top_3": [entry(c) for c in ranked[:3]],
            "industry_avg": benchmarks[code]["avg"],
        }

    all_comps = [c["composite"] for c in graded]
    overall = {
        "avg": round(statistics.mean(all_comps), 1),
        "median": round(statistics.median(all_comps), 1),
        "total_companies": len(graded),
        "total_rows": len(rows),
        "total_industries": len(benchmarks),
        "basis": f"graded companies only (2+ measured signals); groups are Fama-French 30 with {MIN_GROUP}+ graded",
    }

    # Consciousness tiers for consumers (product thresholds, not measurements).
    tiers = {
        "Highly Conscious": {"min": 60, "desc": "Your portfolio average is 60 or higher."},
        "Conscious": {"min": 42, "desc": "Your portfolio average is 42 to 59."},
        "Unaware": {"min": 0, "desc": "Your portfolio average is under 42."},
    }

    output = {
        "name": "Consumer Consciousness Score",
        "patent": "Patent Pending — Morf Innovations LLC",
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "overall": overall,
        "tiers": tiers,
        "industry_benchmarks": benchmarks,
        "alternatives": alternatives,
        "groups_below_minimum": small,
    }
    out = Path("data/consumer_consciousness")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "benchmarks.json", "w") as f:
        json.dump(output, f, indent=2)

    print(f"  graded {len(graded)} of {len(rows)} rows · median {overall['median']} · {len(benchmarks)} groups with "
          f"{MIN_GROUP}+ graded, {len(small)} below")
    for code, b in sorted(benchmarks.items(), key=lambda x: -x[1]["count"]):
        print(f"    {code:6} {b['name'][:44]:44} n={b['count']:3}  median {b['median']}  best {(alternatives[code]['best_option'] or {}).get('company') or f'none ({alternatives[code]["tied_at_top"]} tied)'}")
    print(f"  wrote {out / 'benchmarks.json'}")
    return output


if __name__ == "__main__":
    compute_benchmarks()
