#!/usr/bin/env python3
"""Mark every published row with what is actually measured, and whether it earns a grade.

    python3 publish_coverage.py [data/scores/all_scores.json] [--dry-run]

DECIDED 2026-12-03/04 (Aaron): seed rows are not graded until measured; the site shows coverage, not a
bare 50; a grade needs at least 2 measured signals.

Adds, and never changes an existing field:
  measured_sources     {"H": ["SEC"], "U": ["OSHA"], "M": [], "A": [], "N": []}: each dimension's sources
                       other than "Industry" and "Manual Scoring". An empty list means "Not measured".
  measured_dimensions  the dimensions with at least one measured source
  measured_count       the engine's own real count (leading number of signal_coverage, "4/18 sub-signals
                       with real data"); for seed rows, the number of measured dimensions (OSHA only)
  grade_status         "graded" (engine row, measured_count >= 2), "not_enough_data" (engine row, fewer),
                       or "not_yet_graded" (every seed row: its genome is hand-typed)
  graded               grade_status == "graded"
  coverage_label       "based on N of 18 signals"

The engine keeps 50 for every unmeasured value; consumers (API, site, extension, app) use these fields
to show "Not measured", "based on N of 18 signals" and "Not enough data yet". Idempotent.
"""
import collections as C
import json
import re
import sys
from pathlib import Path

THRESHOLD = 2
NOT_EVIDENCE = {"Industry", "Manual Scoring"}
args = [a for a in sys.argv[1:] if not a.startswith("--")]
dry = "--dry-run" in sys.argv
P = Path(args[0] if args else "data/scores/all_scores.json")
raw = json.load(open(P))
rows = raw if isinstance(raw, list) else raw.get("companies")
if not isinstance(rows, list):
    raise SystemExit(f"  {P}: expected a list of rows (or {{'companies': [...]}}) — stopping")

before = json.dumps(rows, sort_keys=True)
status = C.Counter()
for r in rows:
    if not isinstance(r, dict):
        continue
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
    r["coverage_label"] = f"based on {n} of 18 signals"
    status[st] += 1

# nothing that existed before may change
added = {"measured_sources", "measured_dimensions", "measured_count", "grade_status", "graded", "coverage_label"}
strip = lambda rs: json.dumps([{k: v for k, v in r.items() if k not in added} if isinstance(r, dict) else r for r in rs], sort_keys=True)
if strip(json.loads(before)) != strip(rows):
    raise SystemExit("  an existing field changed — stopping, nothing written")
print(f"  {P}: {len(rows)} rows   " + ", ".join(f"{k} {v}" for k, v in sorted(status.items())))
dims = C.Counter(d for r in rows if isinstance(r, dict) and r.get("_source") != "seed" for d in r["measured_dimensions"])
print("  engine rows measured, by dimension: " + ", ".join(f"{d} {dims[d]}" for d in "HUMAN"))
if dry:
    print("  --dry-run: nothing written.")
    sys.exit(0)
with open(P, "w") as f:
    json.dump(raw, f, indent=2)
print(f"  wrote {P}")
