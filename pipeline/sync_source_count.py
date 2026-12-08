#!/usr/bin/env python3
"""Set the published contributing-source count to what check_continuity measures. From pipeline/:

    python3 sync_source_count.py --dry-run
    python3 sync_source_count.py
    python3 sync_source_count.py --no-bak     # in the nightly, after scoring

The nightly has failed since the withholdings reached the published scores: check_continuity counts
5 sources feeding today's scores, while README, METHODOLOGY, the homepage fallback and the press kit
still say 19. An over-claim fails the score job before collection, so no data has refreshed since.

The number is not typed here. The script runs check_continuity.py, reads "claims X, scores show N" from
its source-count lines, and rewrites X -> N in the same phrases the earlier count fixes used, plus the
extension footer. The nightly runs it after scoring, so the count follows the scores it just produced
(DECISION 2026-12-08). Writes a .bak beside each file unless --no-bak.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

R = Path("..")
FILES = ("README.md", "METHODOLOGY.md", "docs/index.html", "docs/press/index.html", "human-edge/content.js")
DRY = "--dry-run" in sys.argv
BAK = "--no-bak" not in sys.argv

if not Path("check_continuity.py").exists():
    raise SystemExit("  check_continuity.py not found — run from pipeline/")


def continuity():
    p = subprocess.run([sys.executable, "check_continuity.py"], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def source_lines(out):
    return re.findall(r"source count\s+(\S+) claims (\d+), scores show (\d+)", out)


code, out = continuity()
found = source_lines(out)
if not found:
    raise SystemExit("  no source-count lines in check_continuity output — stopping. Output:\n" + out[-2000:])
shown = {int(n) for _, _, n in found}
if len(shown) != 1:
    raise SystemExit(f"  check_continuity reports different measured counts {sorted(shown)} — stopping")
N = shown.pop()
olds = sorted({int(c) for _, c, _ in found if int(c) != N})
registered = {int(c) for c in re.findall(r"registered sources\s+\S+ claims (\d+)", out)}
if set(olds) & registered or len(olds) > 1:
    raise SystemExit(f"  claimed {olds} overlaps the registered count {sorted(registered)} or is not one number — stopping")
print(f"  check_continuity: scores show {N} sources; published claims {sorted({int(c) for _, c, _ in found})}")
if not olds:
    print("  every source-count claim already matches. Nothing to do.")
    sys.exit(0)


def rules(o, n):
    return [
        (rf'(data-live="sources">){o}(<)', rf"\g<1>{n}\2"),
        (rf"\*\*{o} sources feed today", f"**{n} sources feed today"),
        (rf"\*\*{o} of them currently contribute", f"**{n} of them currently contribute"),
        (rf"(-integrated-){o}(-contributing)", rf"\g<1>{n}\2"),
        (rf"(integrated, ){o}( contributing)", rf"\g<1>{n}\2"),
        (rf"\b{o} feeding today", f"{n} feeding today"),
        (rf"\b{o}( (?:public )?(?:data )?sources\b)", rf"{n}\1"),
    ]


changed = []
for rel in FILES:
    p = R / rel
    if not p.exists():
        print(f"  {rel}: not found, skipped")
        continue
    t0 = t = p.read_text()
    n_all = 0
    for o in olds:
        for pat, rep in rules(o, N):
            for m in re.finditer(pat, t):
                ln = t.count("\n", 0, m.start()) + 1
                print(f"    {rel}:{ln}  {m.group(0)!r} -> {re.sub(pat, rep, m.group(0))!r}")
            t, k = re.subn(pat, rep, t)
            n_all += k
    print(f"  {rel}: {n_all} replacement(s)")
    if t != t0:
        changed.append(rel)
        if not DRY:
            if BAK:
                shutil.copy2(p, p.with_name(p.name + ".bak"))
            p.write_text(t)

if DRY:
    print("  --dry-run: nothing written.")
    sys.exit(0)

code, out = continuity()
left = [x for x in source_lines(out) if x[1] != x[2]]
print()
for f, c, n in source_lines(out):
    print(f"  {'OK' if c == n else 'XX'} source count  {f} claims {c}, scores show {n}")
print(f"  check_continuity exit code {code}: {'PASSED' if code == 0 else 'FAILED'}")
if code != 0:
    print("  remaining failures:")
    for l in out.splitlines():
        if l.strip().startswith("- "):
            print("   ", l.strip())
if left:
    print("  source-count claims still disagree — a phrase this script does not know. Paste the lines above.")
print("\n  files to commit:", " ".join("../" + c for c in changed) or "none")
