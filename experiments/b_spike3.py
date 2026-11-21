"""THROWAWAY SPIKE part 3 (idea B, reviewer's framing): what the agent does in its first E seconds.
Only turns still running at E count (short tasks need no ETA). Aggregates only."""
import sys, statistics as st
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import b_spike as b

T = [t for t in b.turns() if t["gap"] < b.LONG_GAP and not t["asks"]]
for E in (15, 30):
    R = [t for t in T if t["dur"] > E]
    cut = int(len(R) * 0.7); cal, test = R[:cut], R[cut:]
    def feat(t):
        early = [n for x, n in t.get("names", []) if x - t["start"] <= E]
        heavy = any(n in ("Agent", "Skill", "WebSearch", "WebFetch") for n in early)
        return ("heavy" if heavy else "light") + f"/{min(len(early), 3)}"
    print(f"\nE={E}s: {len(R)} of {len(T)} turns still running ({len(R)/len(T):.0%}); long = total > 5 min")
    g = defaultdict(list)
    for t in R: g[feat(t)].append(t)
    for k in sorted(g):
        xs = g[k]
        print(f"  {k:8s} n={len(xs):4d}  P(long) {sum(t['dur'] > 300 for t in xs)/len(xs):4.0%}  "
              f"left p50 {b.fmt(b.q([t['dur']-E for t in xs], .5))}  left p90 {b.fmt(b.q([t['dur']-E for t in xs], .9))}")
    for name, key in (("no information", lambda t: 0), ("first-E-seconds tools", feat), ("tools x category", lambda t: (feat(t), t["cat"]))):
        grp = defaultdict(list)
        for t in cal: grp[key(t)].append(t["dur"] - E)
        glob = b.q([t["dur"] - E for t in cal], .9)
        bd = [b.q(grp[key(t)], .9) if len(grp[key(t)]) >= 20 else glob for t in test]
        cov = sum(t["dur"] - E <= x for t, x in zip(test, bd)) / len(test)
        print(f"  bound on time LEFT, {name:22s} coverage {cov:5.1%}  median {b.fmt(st.median(bd))}  "
              f"median bound/actual-left {st.median(x/(t['dur']-E) for t, x in zip(test, bd)):5.1f}x")
