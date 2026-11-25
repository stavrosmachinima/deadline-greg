"""What does a 75-80% target buy? Same data, filters and split as series_eta.py (project grouping)."""
import math, statistics as st, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "greg" / "src"))
from greg.transcripts import _file_turns, default_root

def q(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, math.ceil(p * (len(s) + 1)) - 1)]

groups = {}
for f in sorted(default_root().glob("*/*.jsonl")):
    groups.setdefault(f.parent.name, []).extend(t for t in _file_turns(f, 0) if t.gap < 600 and not t.asked)
S = [sorted(g, key=lambda t: t.start) for g in groups.values() if g]
starts = sorted(t.start for s in S for t in s)
cut = starts[int(0.7 * len(starts))]
cal = [t.dur for s in S for t in s if t.start < cut]
test = [t.dur for s in S for t in s if t.start >= cut]

def show(name, b, test):  # b: one bound per test item
    cov = sum(x <= bb for x, bb in zip(test, b)) / len(test)
    print(f"  {name:22s} cover {cov:4.0%}  bound/actual median {st.median(bb / x for x, bb in zip(test, b)):5.1f}x"
          f"  share with bound >5x actual {sum(bb > 5 * x for x, bb in zip(test, b)) / len(test):4.0%}")

med = st.median(cal)
print(f"SINGLE TASK up front (test {len(test)}), median {med:.0f}s")
for p in (.5, .75, .8, .9):
    b = q(cal, p)
    show(f"p{int(p * 100)} = {b:.0f}s", [b] * len(test), test)
show(f"median x2.9 = {med * 2.9:.0f}s", [med * 2.9] * len(test), test)

def windows(n, is_test):
    for s in S:
        for i in range(0, len(s) - n + 1, n if is_test else 1):
            w = s[i:i + n]
            if (w[0].start >= cut) if is_test else (w[-1].start < cut):
                yield [t.dur for t in w]

n = 10
cal_w, test_w = list(windows(n, False)), list(windows(n, True))
tot = [sum(w) for w in test_w]
for k in (3, 5):
    pace = lambda w: (n - k) * sum(w[:k]) / k
    r = [sum(w[k:]) / pace(w) for w in cal_w]
    print(f"IN FLIGHT, {k} of {n} steps done, own pace (test {len(test_w)})")
    for p in (.5, .75, .8, .9):
        show(f"p{int(p * 100)}", [sum(w[:k]) + q(r, p) * pace(w) for w in test_w], tot)
