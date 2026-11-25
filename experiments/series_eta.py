"""Series-ETA backtest on local Claude Code turns: does summing N consecutive tasks tame the ETA?
Same filters and conformal quantile as greg audit / b_spike. Fit on the first 70% of time, test on the rest.
Run: python3 experiments/series_eta.py [session|project]   (results: experiments/results/series_eta.txt)"""
import math, random, statistics as st, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "greg" / "src"))
from greg.transcripts import _file_turns, default_root


def q(xs, p):  # conformal rank ceil(p(n+1)), as in b_spike.py
    s = sorted(xs)
    return s[min(len(s) - 1, math.ceil(p * (len(s) + 1)) - 1)]


BY = sys.argv[1] if len(sys.argv) > 1 else "session"  # "session": one transcript file; "project": one folder
groups = {}
for f in sorted(default_root().glob("*/*.jsonl")):
    key = f if BY == "session" else f.parent.name
    groups.setdefault(key, []).extend(t for t in _file_turns(f, 0) if t.gap < 600 and not t.asked)
sessions = [sorted(g, key=lambda t: t.start) for g in groups.values() if g]
print(f"series = consecutive tasks within one {BY}")
starts = sorted(t.start for s in sessions for t in s)
cut = starts[int(0.7 * len(starts))]
cal_turns = [t.dur for s in sessions for t in s if t.start < cut]
print(f"turns {len(starts)}  sessions {len(sessions)}  calibration turns {len(cal_turns)}")


def windows(n, test):  # n consecutive kept turns of one session; test windows don't overlap
    for s in sessions:
        for i in range(0, len(s) - n + 1, n if test else 1):
            w = s[i:i + n]
            if (w[0].start >= cut) if test else (w[-1].start < cut):
                yield [t.dur for t in w]


def factor_off(pred, act):  # typical multiplicative miss of a point ETA
    return math.exp(st.median(abs(math.log(p / a)) for p, a in zip(pred, act)))


def cover(b, test):
    return sum(x <= bb for x, bb in zip(test, b)) / len(test)


def wide(b, test):
    return st.median(bb / x for x, bb in zip(test, b))


random.seed(0)
print("\nUP FRONT: total of N consecutive tasks (goal: 90% bound covers 90%)")
print(" N  test | point ETA off by | iid 90% bound: cover  bound/actual | real-window 90% bound: cover  bound/actual | p90/p50")
for n in (1, 3, 5, 10, 20, 30):
    cal = [sum(w) for w in windows(n, False)]
    test = [sum(w) for w in windows(n, True)]
    if len(cal) < 20 or len(test) < 8:
        print(f"{n:2d}  too few (cal {len(cal)}, test {len(test)})")
        continue
    sims = [sum(random.choices(cal_turns, k=n)) for _ in range(20000)]
    iid = q(sims, .9)
    emp = q(cal, .9)
    print(f"     (spread p90/p50 of sums: if tasks were independent {iid / st.median(sims):.1f}x, real windows {emp / st.median(cal):.1f}x)")
    print(f"{n:2d} {len(test):5d} | {factor_off([st.median(cal)] * len(test), test):8.1f}x       |"
          f" {cover([iid] * len(test), test):12.0%} {wide([iid] * len(test), test):9.1f}x    |"
          f" {cover([emp] * len(test), test):19.0%} {wide([emp] * len(test), test):9.1f}x    | {emp / st.median(cal):5.1f}x")

for n in (10, 20):
    cal_w, test_w = list(windows(n, False)), list(windows(n, True))
    if len(cal_w) < 20 or len(test_w) < 8:
        print(f"\nIN FLIGHT, N={n}: too few (cal {len(cal_w)}, test {len(test_w)})")
        continue
    tot = [sum(w) for w in test_w]
    print(f"\nIN FLIGHT, N={n} (test series {len(test_w)}): k tasks done, predict the total")
    print(" k | history only: off by  cover  bound/actual | own pace (k done x calibrated factor): off by  cover  bound/actual")
    for k in (1, 3, n // 2, n - 2):
        rest_cal = [sum(w) for w in windows(n - k, False)]
        h_pt = [sum(w[:k]) + st.median(rest_cal) for w in test_w]
        h_bd = [sum(w[:k]) + q(rest_cal, .9) for w in test_w]
        pace = lambda w: (n - k) * sum(w[:k]) / k  # tqdm-style: remaining = remaining count x mean so far
        r = [sum(w[k:]) / pace(w) for w in cal_w]
        p_pt = [sum(w[:k]) + st.median(r) * pace(w) for w in test_w]
        p_bd = [sum(w[:k]) + q(r, .9) * pace(w) for w in test_w]
        print(f"{k:2d} | {factor_off(h_pt, tot):17.1f}x {cover(h_bd, tot):6.0%} {wide(h_bd, tot):9.1f}x    |"
              f" {factor_off(p_pt, tot):39.1f}x {cover(p_bd, tot):6.0%} {wide(p_bd, tot):9.1f}x")

# within-group correlation: does a group's first half predict its second half?
pairs = [(st.mean(t.dur for t in s[:len(s) // 2]), st.mean(t.dur for t in s[len(s) // 2:])) for s in sessions if len(s) >= 6]
print(f"\ncorr(log mean task time, first half vs second half), {BY}s with 6+ tasks, n={len(pairs)}: "
      f"{st.correlation([math.log(a) for a, _ in pairs], [math.log(b) for _, b in pairs]):.2f}")
