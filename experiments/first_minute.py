"""The banner idea: at elapsed t (1, 2, 5, 10 min), for tasks still running, give a 70-75% 'done by' and a range.
No step total: only elapsed time and tool calls so far. Same data/split as experiments/series_eta.py."""
import math, statistics as st, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "greg" / "src"))
from greg.transcripts import _file_turns, default_root

def q(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, math.ceil(p * (len(s) + 1)) - 1)]

turns = [t for f in sorted(default_root().glob("*/*.jsonl")) for t in _file_turns(f, 0) if t.gap < 600 and not t.asked]
turns.sort(key=lambda t: t.start)
cut = turns[int(0.7 * len(turns))].start
cal = [t for t in turns if t.start < cut]
test = [t for t in turns if t.start >= cut]

def shortest(xs, p):
    lz = sorted(math.log(x) for x in xs); n = len(lz); m = max(1, math.ceil(p * n))
    i = min(range(n - m + 1), key=lambda i: lz[i + m - 1] - lz[i])
    return math.exp(lz[i]), math.exp(lz[i + m - 1])

def m(s):
    return f"{s / 60:.1f}m" if s >= 90 else f"{s:.0f}s"

print(f"tasks: fit {len(cal)}, test {len(test)}; median task {m(st.median(t.dur for t in turns))}")
for t0 in (60, 120, 300, 600):
    c = [t for t in cal if t.dur > t0]
    x = [t for t in test if t.dur > t0]
    if len(c) < 20 or len(x) < 10:
        print(f"\nt={m(t0)}: too few (fit {len(c)}, test {len(x)})"); continue
    print(f"\nAT {m(t0)}: {len(x) / len(test):.0%} of tasks still running (fit {len(c)}, test {len(x)})")
    for p in (.7, .75):
        b = q([t.dur for t in c], p)
        print(f"  {p:.0%} 'done by' = {m(b)} total: held {sum(t.dur <= b for t in x) / len(x):.0%},"
              f" time left shown {m(b - t0)} vs real left median {m(st.median(t.dur - t0 for t in x))},"
              f" shown/real left median {st.median((b - t0) / (t.dur - t0) for t in x):.1f}x")
        lo, hi = shortest([t.dur for t in c], p)
        print(f"     narrowest {p:.0%} range of total {m(lo)}-{m(hi)} ({hi / lo:.1f}x), held {sum(lo <= t.dur <= hi for t in x) / len(x):.0%}")
    # refine with tool calls made so far: busier-than-median vs quieter, separate bounds
    calls = lambda t: sum(s <= t0 for s in t.tool_ts)
    med = st.median(calls(t) for t in c)
    for name, keep in (("few calls", lambda t: calls(t) <= med), ("many calls", lambda t: calls(t) > med)):
        cc, xx = [t for t in c if keep(t)], [t for t in x if keep(t)]
        if len(cc) < 10 or len(xx) < 5:
            continue
        b = q([t.dur for t in cc], .75)
        print(f"  75% by calls so far ({name}, <= or > {med:.0f}): done by {m(b)}, held {sum(t.dur <= b for t in xx) / len(xx):.0%}"
              f" (test {len(xx)}), shown/real left {st.median((b - t0) / (t.dur - t0) for t in xx):.1f}x")
