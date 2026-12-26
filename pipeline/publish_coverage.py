#!/usr/bin/env python3
"""Mark every published row with what is actually measured, and whether it earns a grade.

    python3 publish_coverage.py [data/scores/all_scores.json] [--dry-run]

Also importable: `from publish_coverage import annotate_row` (the API uses it for rows it builds itself).

DECIDED 2026-12-03/04 (Aaron): seed rows are not graded until measured; the site shows coverage, not a
bare 50; a grade needs at least 2 measured signals.

Adds, and never changes an existing field:
  measured_sources     {"H": ["SEC"], "U": ["OSHA"], "M": [], "A": [], "N": []}: each dimension's sources
                       other than "Industry" and "Manual Scoring". An empty list means "Not measured".
  measured_dimensions  the dimensions with at least one measured source
  measured_count       the engine's own real count (leading number of signal_coverage, "4/20 sub-signals
                       with real data"); for seed rows, the number of measured dimensions (OSHA only)
  grade_status         "graded" (engine row, measured_count >= 2), "not_enough_data" (engine row, fewer),
                       or "not_yet_graded" (every seed row: its genome is hand-typed)
  graded               grade_status == "graded"
  coverage_label       "based on N of 21 signals"
"""
import collections as C
import json
import re
import sys
from pathlib import Path

THRESHOLD = 2
NOT_EVIDENCE = {"Industry", "Manual Scoring"}
ADDED = ("measured_sources", "measured_dimensions", "measured_count", "grade_status", "graded", "coverage_label",
         "peer_median", "peer_n", "graded_median", "graded_n", "reasons", "score_math")
PEER_MIN = 8   # peer medians 2026-12-09: a group median needs this many graded companies


def annotate_row(r, seed=None):
    """Add the coverage fields to one row, in place, and return it. seed=None: decide from _source."""
    if not isinstance(r, dict):
        return r
    if seed is None:
        seed = r.get("_source") == "seed"
    ms = {d: [s for s in ((((r.get("genome") or {}).get(d) or {}).get("sources")) or []) if s not in NOT_EVIDENCE] for d in "HUMAN"}
    m = re.match(r"\s*(\d+)", str(r.get("signal_coverage") or ""))
    n = sum(1 for d in ms if ms[d]) if (seed or not m) else int(m.group(1))
    st = "not_yet_graded" if seed else ("graded" if n >= THRESHOLD else "not_enough_data")
    r["measured_sources"] = ms
    r["measured_dimensions"] = [d for d in "HUMAN" if ms[d]]
    r["measured_count"] = n
    r["grade_status"] = st
    r["graded"] = st == "graded"
    r["coverage_label"] = f"based on {n} of 21 signals"
    return r


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    P = Path(args[0] if args else "data/scores/all_scores.json")
    raw = json.load(open(P))
    rows = raw if isinstance(raw, list) else raw.get("companies")
    if not isinstance(rows, list):
        raise SystemExit(f"  {P}: expected a list of rows (or {{'companies': [...]}}) — stopping")
    strip = lambda rs: json.dumps([{k: v for k, v in r.items() if k not in ADDED} if isinstance(r, dict) else r for r in rs], sort_keys=True)
    before = strip(rows)
    for r in rows:
        annotate_row(r)
    if strip(rows) != before:
        raise SystemExit("  an existing field changed — stopping, nothing written")
    # Peer medians for the company page (DECIDED 2026-12-09, replacing typed SECTOR_MEDIANS and SP500_AVG).
    import statistics
    g = [r for r in rows if isinstance(r, dict) and r.get("grade_status") == "graded"
         and isinstance(r.get("composite"), (int, float))]
    allm = round(statistics.median([r["composite"] for r in g]), 1) if g else None
    by = C.defaultdict(list)
    for r in g:
        if r.get("industry_group"):
            by[r["industry_group"]].append(r["composite"])
    med = {k: round(statistics.median(v), 1) for k, v in by.items() if len(v) >= PEER_MIN}
    for r in rows:
        if isinstance(r, dict):
            r["peer_median"] = med.get(r.get("industry_group"))
            r["peer_n"] = len(by.get(r.get("industry_group"), []))
            r["graded_median"] = allm
            r["graded_n"] = len(g)
    # Why this score 2026-12-25: the facts behind each measured signal, and the composite written out (reasons.py).
    # A failure here never blocks the scores; the rows then carry no reasons.
    try:
        import reasons as _reasons
        n_, missing_ = _reasons.add_reasons(rows)
        print(f"  reasons on {n_} rows; measured signals without a sentence: "
              + (", ".join(f"{k} {len(v)} ({', '.join(str(x) for x in v[:5])})" for k, v in sorted(missing_.items())) or "none"))
    except Exception as e:
        print(f"  !! reasons not added: {type(e).__name__}: {e}")
        for r in rows:
            if isinstance(r, dict):
                r.pop("reasons", None)
                r.pop("score_math", None)
    print(f"  graded median {allm} (n={len(g)}); group medians where {PEER_MIN}+ graded: "
          + ", ".join(f"{k} {v} (n={len(by[k])})" for k, v in sorted(med.items(), key=lambda x: -len(by[x[0]]))))
    small = sorted((k, len(v)) for k, v in by.items() if len(v) < PEER_MIN)
    print(f"  groups under {PEER_MIN} graded (no peer median): " + ", ".join(f"{k} {n}" for k, n in small))
    status = C.Counter(r["grade_status"] for r in rows if isinstance(r, dict))
    print(f"  {P}: {len(rows)} rows   " + ", ".join(f"{k} {v}" for k, v in sorted(status.items())))
    dims = C.Counter(d for r in rows if isinstance(r, dict) and r.get("_source") != "seed" for d in r["measured_dimensions"])
    print("  engine rows measured, by dimension: " + ", ".join(f"{d} {dims[d]}" for d in "HUMAN"))
    if dry:
        print("  --dry-run: nothing written.")
        return
    with open(P, "w") as f:
        json.dump(raw, f, indent=2)
    print(f"  wrote {P}")
    # HUMAN Decline, Heartbeat and Wave 2026-12-25: built from the rows just written. A failure keeps last night's pages.
    try:
        import human_pages as _pages
        d = _pages.build(rows, P.resolve().parent.parent / "human_pages")
        print(f"  human pages: {d['decline']['with_signs']} companies with a warning sign, {d['heartbeat']['count']} events, {len(d['wave']['industries'])} industries")
    except Exception as e:
        print(f"  !! human pages not rebuilt: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
