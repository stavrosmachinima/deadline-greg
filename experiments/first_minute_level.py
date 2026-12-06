"""First minute, follow-up to first_minute_flag.py (asked 2026-12-06). Flag by effort level alone: a level is flagged
when most of the user's other tasks at that level ran past 60 s (at least 20 tasks there). For a user who never
changes effort, that is what the full model comes down to. A flagged task shows, every 10 s from 10 s, the band over
the other tasks at its level still running; at 60 s the normal band takes over. The early high end is swept to find
where the tasks that run long hold ~70% (the target asked for; tuned on the same history, so in-sample). Three
displays: the full range (ETA 2-5 min), the high end only (ETA <5 min), a word with no number.
Run: python3 experiments/first_minute_level.py"""
import bisect, collections, math, statistics as st
from first_minute_flag import EG, HIGH_P, MIN_HIST, MIN_SHOW, SUBAGENT_TASKS, TICK, label, load, mins, q

LEVEL = lambda x: {0: 'low/medium', 1: 'high', 2: 'xhigh/max'}.get(EG.get(x['eff']), 'unknown')
HPS = (.7, .75, .8, .85, .9)  # early high end, as a quantile of the tasks at the level still running
MIN_LEVEL = 20  # tasks at a level before it can be flagged


def band(s, t, hp):  # eta.ts bounds, high end at hp
    k = bisect.bisect_right(s, t)
    return None if len(s) - k < MIN_HIST else (q(s, .5, k), q(s, hp, k))


def flagged(s):  # s: the other tasks at this level
    return len(s) >= MIN_LEVEL and st.mean(d > MIN_SHOW for d in s) >= .5


def run(name, E):
    by = collections.defaultdict(list)
    for x in E:
        by[LEVEL(x)].append(x['d'])
    every = sorted(x['d'] for x in E)
    print(f"\n=== {name}: {len(E)} tasks, {st.mean(x['d'] > MIN_SHOW for x in E):.0%} past 60 s")
    for lv, ds in sorted(by.items(), key=lambda kv: -len(kv[1])):
        print(f"  {lv:10} {len(ds):3} tasks, {st.mean(d > MIN_SHOW for d in ds):3.0%} past 60 s"
              f"{' -> flagged' if lv != 'unknown' and flagged(ds) else ''}")
    rows = []
    for hp in HPS:
        r = dict(lh=[], ah=[], lw=0, nl=0, ss=0, ns=0, over=[], climb=[], wt=[], wk=[])
        for x in E:
            lv, long_ = LEVEL(x), x['d'] > MIN_SHOW
            s = sorted(by[lv])
            s.remove(x['d'])
            on = lv != 'unknown' and flagged(s)
            early = [(t, b) for t in range(TICK, min(math.ceil(x['d']), MIN_SHOW), TICK) if on and (b := band(s, t, hp))]
            r['ah'] += [b[1] >= x['d'] for _, b in early]
            r['wt'] += [long_] * len(early)  # the word, by tick: shown on a task that does run past 60 s
            if early:
                r['wk'].append(long_)
            if long_:
                r['nl'] += 1
                r['lw'] += bool(early)
                r['lh'] += [b[1] >= x['d'] for _, b in early]
                if early:
                    o = every[:]
                    o.remove(x['d'])
                    b60 = band(o, MIN_SHOW, HIGH_P)
                    r['climb'].append(bool(b60 and mins(b60[1] - MIN_SHOW) > mins(early[-1][1][1] - early[-1][0])))
            else:
                r['ns'] += 1
                r['ss'] += bool(early)
                if early:  # what the first number said vs the time really left
                    t, b = early[0]
                    r['over'].append((b[1] - t) / (x['d'] - t))
        rows.append((hp, r))
    print(f"\n  {'high end':>8} {'held, long':>10} {'held, all':>9} {'long w/ early':>13} {'short shown':>11}"
          f" {'short: shown/real left':>22} {'climb at 60 s':>13}")
    for hp, r in rows:
        mean = lambda v: f"{st.mean(v):.0%}" if v else '-'
        print(f"  {hp:8.0%} {mean(r['lh']):>10} {mean(r['ah']):>9} {r['lw'] / max(1, r['nl']):13.0%}"
              f" {r['ss'] / max(1, r['ns']):11.0%} {(f'{st.median(r['over']):.1f}x' if r['over'] else '-'):>22}"
              f" {mean(r['climb']):>13}")
    r = rows[0][1]
    if r['wk']:
        print(f"  per 100 prompts: {100 * rows[0][1]['lw'] / len(E):.0f} long tasks get an early signal, "
              f"{100 * rows[0][1]['ss'] / len(E):.0f} short ones show it and end inside the minute.")
        print(f"  a word instead of a number ('long one'): right on {st.mean(r['wk']):.0%} of the tasks that show it, "
              f"{st.mean(r['wt']):.0%} of the ticks it is on screen.")
    for lv, ds in by.items():
        if lv == 'unknown' or not flagged(ds):
            continue
        s = sorted(ds)
        for hp in HPS:
            texts = [(label(b, t), f'ETA <{mins(b[1] - t)} min') if (b := band(s, t, hp)) else ('-', '-') for t in (10, 30, 50)]
            print(f"  {lv} at 10 / 30 / 50 s, high end {hp:.0%}: " + ' | '.join(a for a, _ in texts)
                  + '   high end only: ' + ' | '.join(b for _, b in texts))
    print(f"  then at 60 s the normal band: {label(band(every, MIN_SHOW, HIGH_P), MIN_SHOW)}")


CC, CX = load()
print("held, long: early ticks on tasks past 60 s whose high end covered the real end. held, all: every early tick.\n"
      "long w/ early: tasks past 60 s that show something from 10 s. short shown: tasks under 60 s that show it.\n"
      "short: shown/real left: on those, the first high end shown over the time really left (median).\n"
      "climb at 60 s: the minutes-left high end goes up when the normal band takes over.")
run('Claude Code', CC)
run(f'Codex (user threads; {SUBAGENT_TASKS[0]} tasks in subagent rollouts left out)', CX)
