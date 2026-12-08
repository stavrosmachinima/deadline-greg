"""greg-eta's ETA band (mod/hooks/eta.ts), replayed on the history the mod loads: top-level transcripts, newest first
until 600 tasks, parsed like `taskDurations`. Leave-one-out: each task over 60 s is replayed every 10 s (the mod's
refresh) against the other tasks. Part 1: display rules (0.2.4 froze the first range and only let it shrink; 0.2.5
recomputes it each tick). Part 2: does a signal known at runtime (effort, model, ...) improve the 0.2.5 band?
Reruns drift as transcripts grow; tasks still running count with their time so far, as in the mod.
Run: python3 experiments/band_replay.py [--durations FILE | --codex]  (FILE: a JSON list of seconds from another
agent; --codex: Codex rollouts with effort and model, user threads only, so Part 2 runs too)"""
import bisect, collections, glob, json, math, os, re, statistics as st, sys
from datetime import datetime

MIN_SHOW, MIN_HIST, LOW_P, HIGH_P, TARGET, TICK = 60, 20, .5, .75, 600, 10  # eta.ts, register.tsx (balanced)
SKIP = ('<local-command', '<system-reminder', '<task-notification')
EFFORT = re.compile(r'"output_config":\{[^{}]*?"effort":"(\w+)"')
MODEL = re.compile(r'"model":"(claude-[^"]+)"')
CMD = re.compile(r'<command-name>/?([^<]+)</command-name>')


def prompt_text(d, c):  # eta.ts promptText
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary'):
        return None
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c):
            return None
        c = ' '.join(b['text'] for b in c if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str))
    return c if isinstance(c, str) and c.strip() and not c.startswith(SKIP) else None


def tasks_of(path):
    """eta.ts taskDurations, plus what the mod can know about each task: effort and model of its first request (the
    transcript's "api-request" lines), slash command, previous task, project, when it first spawned a subagent."""
    tasks, cur = [], None
    for line in open(path, errors='ignore'):
        if '"api-request' in line[:120]:  # huge lines: a regex, no JSON parse
            if '"type":"api-request"' in line[:120] and cur and not cur['req']:
                e, m = EFFORT.search(line), MODEL.search(line)
                cur.update(req=True, eff=e and e.group(1), model=m and m.group(1))
            continue
        try:
            d = json.loads(line)
            t = datetime.fromisoformat(d['timestamp'].replace('Z', '+00:00')).timestamp()
            c = d['message'].get('content') if isinstance(d.get('message'), dict) else None
            p = prompt_text(d, c)
        except Exception:
            continue
        if p is not None and '[Request interrupted by user' not in p:
            if cur:
                tasks.append(cur)
            cm = CMD.search(p[:600])
            cur = dict(start=t, ev=[], ms=0, intr=False, asked=False, req=False, eff=None, model=None,
                       cmd=cm and cm.group(1).strip(), agent_at=None)
            continue
        if not cur:
            continue
        if p is not None:
            cur['intr'] = True
        if d.get('type') == 'system' and d.get('subtype') == 'turn_duration' and isinstance(d.get('durationMs'), (int, float)):
            cur['ms'] += d['durationMs']
        if d.get('type') in ('user', 'assistant') and not d.get('isSidechain'):
            cur['ev'].append(t)
            for b in c if d['type'] == 'assistant' and isinstance(c, list) else ():
                if isinstance(b, dict) and b.get('type') == 'tool_use':
                    cur['asked'] |= b.get('name') == 'AskUserQuestion'
                    if b.get('name') in ('Agent', 'Task', 'Workflow') and cur['agent_at'] is None:
                        cur['agent_at'] = t - cur['start']
    if cur:
        tasks.append(cur)
    out, prev = [], None
    for k in tasks:
        if not k['ev']:
            continue
        ev = sorted([k['start']] + k['ev'])
        gap = max((b - a for a, b in zip(ev, ev[1:])), default=0)
        dur = k['ms'] / 1000 if k['ms'] else ev[-1] - k['start']
        if not k['intr'] and not k['asked'] and dur > 1 and gap < 600:
            out.append(dict(d=round(dur, 1), eff=k['eff'], model=k['model'], cmd=k['cmd'], agent_at=k['agent_at'],
                            prev=prev, proj=os.path.dirname(path)))
        prev = dur
    return out


def codex_tasks(path):
    """mod/codex/rollout.ts codexDurations, plus effort and model (turn_context) and the previous task. Subagent
    rollouts are skipped (rollout.ts still counts them; they end in seconds, so the band past 60 s is the same)."""
    out, cur, prev, cwd = [], None, None, None
    for line in open(path, errors='ignore'):
        if not any(k in line[:200] for k in ('"task_', '"turn_aborted"', '"turn_context"', '"session_meta"')):
            continue
        try:
            j = json.loads(line)
        except Exception:
            continue
        p = j.get('payload') or {}
        if j.get('type') == 'session_meta':
            if isinstance(p.get('source'), dict) and 'subagent' in p['source']:
                return []
            cwd = p.get('cwd')
        elif p.get('type') == 'task_started':
            cur = dict(skip=(p.get('turn_attribution') or {}).get('turn_trigger') == 'guardian_review', eff=None, model=None)
        elif j.get('type') == 'turn_context' and cur:
            cur.update(eff=p.get('effort'), model=p.get('model'))
        elif p.get('type') == 'task_complete' and cur:
            d = p['duration_ms'] / 1000 if p.get('duration_ms') is not None else (p.get('completed_at') or 0) - (p.get('started_at') or 0)
            if d > 0 and not cur['skip']:
                out.append(dict(d=round(d, 1), eff=cur['eff'], model=cur['model'], cmd=None, agent_at=None, prev=prev, proj=cwd))
                prev = d
            cur = None
        elif p.get('type') == 'turn_aborted':
            cur = None
    return out


DUR = sys.argv[sys.argv.index('--durations') + 1] if '--durations' in sys.argv else None
CODEX = '--codex' in sys.argv
if DUR:  # another agent's history (opencode, Codex): durations only, so Part 1 only
    T = [{'d': s} for s in json.load(open(DUR))]
    source = f"{len(T)} tasks from {os.path.basename(DUR)}"
elif CODEX:
    T, n_files = [], 0
    for f in sorted(glob.glob(os.path.expanduser('~/.codex/sessions/**/rollout-*.jsonl'), recursive=True),
                    key=os.path.getmtime, reverse=True):
        if len(T) >= TARGET:
            break
        T += codex_tasks(f)
        n_files += 1
    source = f"{len(T)} Codex tasks from the {n_files} newest rollouts (subagent rollouts left out)"
else:
    files = sorted(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')), key=os.path.getmtime, reverse=True)
    T, n_files = [], 0
    for f in files:  # register.tsx: newest first, stop once 600 tasks are in
        if len(T) >= TARGET:
            break
        T += tasks_of(f)
        n_files += 1
    source = f"{len(T)} tasks from the {n_files} newest transcripts"
ALL = sorted(x['d'] for x in T)
LONG = [x for x in T if x['d'] > MIN_SHOW]
mins = lambda s: max(1, math.floor(s / 60 + .5))  # eta.ts mins (JS Math.round)


def q(s, k, p):  # eta.ts quantile, over s[k:] of a sorted list
    n = len(s) - k
    return s[k + min(n - 1, max(0, math.ceil(p * (n + 1)) - 1))]


def fresh(s, t, hi_p=HIGH_P):  # eta.ts bounds: (median, high end) of the past tasks still running at t
    k = bisect.bisect_right(s, t)
    return None if len(s) - k < MIN_HIST else (q(s, k, LOW_P), q(s, k, hi_p))


def label(b, t):  # eta.ts status text, without the done-by clock
    if not b:
        return f'running · {mins(t)}m'
    lo, hi = b[0] - t, b[1] - t
    return f'ETA <{mins(hi)} min' if lo < 60 or mins(lo) >= mins(hi) else f'ETA {mins(lo)}-{mins(hi)} min'


def loo(s, v):
    s = s[:]
    s.remove(v)
    return s


# Part 1: display rules
clamp = lambda s, f: (min(s[0], f[0]), min(s[1], f[1])) if s and f else s or f  # 0.2.4
RULES = [('A  0.2.4: first range, only shrinks', clamp, HIGH_P, TICK),
         ('B  0.2.5: recomputed each tick', lambda s, f: f, HIGH_P, TICK),
         ('C  A, re-anchored once passed', lambda s, f: f if s and f and s[1] < f[0] else clamp(s, f), HIGH_P, TICK),
         ('A, high end at 80%', clamp, .8, TICK),
         ('A, high end at 90%', clamp, .9, TICK),
         ('A, high end at 95%', clamp, .95, TICK),
         ('B, recomputed once a minute', lambda s, f: f, HIGH_P, 60)]
LENGTHS = ('ends by 4 min', '4-6.5 min', 'over 6.5 min')


def replay(pick, hi_p, every):
    """Ticks every 10 s from 60 s until the task ends; `pick(shown, fresh)` sets the range, every `every` s."""
    ticks = numbered = held = lied = climbs = 0
    by_len = {k: [0, 0, 0] for k in LENGTHS}  # ticks, ticks with a number, of those held
    for x in LONG:
        d, s, shown, last, lie = x['d'], loo(ALL, x['d']), None, None, False
        row = by_len[LENGTHS[0] if d <= 240 else LENGTHS[1] if d <= 390 else LENGTHS[2]]
        for t in range(MIN_SHOW, math.ceil(d), TICK):
            if (t - MIN_SHOW) % every == 0:
                shown = pick(shown, fresh(s, t, hi_p))
            ticks += 1
            row[0] += 1
            if not shown or t >= shown[1]:  # 'running · 7m' (0.2.4 past the high end: 'running long · 7m')
                continue
            hi, ok = mins(shown[1] - t), shown[1] >= d
            numbered += 1
            held += ok
            row[1] += 1
            row[2] += ok
            lie |= hi == 1 and d - t >= 120  # 'ETA <1 min' with 2+ min left
            climbs += last is not None and hi > last
            last = hi
        lied += lie
    return held / numbered, 1 - numbered / ticks, lied / len(LONG), climbs / len(LONG), by_len


print(f"{source}, {len(LONG)} over 60 s\n")
print("Part 1: display rules. held = the high end covered the real end, over ticks showing a number (target 75%).\n"
      "no number = ticks showing 'running · 7m'. false <1 min = tasks that showed 'ETA <1 min' with 2+ min left.\n"
      "climbs = times per task the high end shown went up. Last column: what each rule shows at 60 s.\n")
print(f"{'rule':36} {'held':>4} {'no number':>10} {'false <1 min':>13} {'climbs':>7}   at 60 s")
part1 = {}
for name, pick, hi_p, every in RULES:
    held, none, lied, climbs, by_len = part1[name] = replay(pick, hi_p, every)
    print(f"{name:36} {held:4.0%} {none:10.0%} {lied:13.0%} {climbs:7.1f}   {label(fresh(ALL, 60, hi_p), 60)}")
    print('    ' + ' | '.join(f"{k}: held {r[2] / r[1]:.0%}, number on {r[1] / r[0]:.0%} of ticks" for k, r in by_len.items()))
print('\nB on the full history, at each elapsed minute:\n    ' +
      ' | '.join(f"{t // 60}m {label(fresh(ALL, t), t)}" for t in range(60, 481, 60)))


# Part 1b: jitter. B's two quantiles step up as the past tasks still running drop out one at a time, while the clock
# counts them down, so the minutes shown zigzag: live logs (2026-12-07/08) show the high end reversing 0.46-0.54 times
# per minute on screen, and a climb undone within 60 s every 5-6 min (2-4 > 2-5 > 2-4).
def smoothed(w, even=True):  # eta.ts bounds since 0.4.4 (w = SMOOTH_S): B averaged over elapsed t-w..t+w, 10 s
    # steps; the window shrinks evenly to where B exists (from 60 s, while 20 past tasks still run). even=False: cut
    # at 60 s on the left only, which tilts the mean up.
    def b(s, t):
        f = fresh(s, t)
        rs = [f] if f else []
        for k in range(TICK, w + 1, TICK):
            later = f and fresh(s, t + k)
            if not later or (even and t - k < MIN_SHOW):
                break
            rs += [later] + ([fresh(s, t - k)] if t - k >= MIN_SHOW else [])
        return f and (sum(x[0] for x in rs) / len(rs), sum(x[1] for x in rs) / len(rs))
    return b


def climb_by(m):  # stateful, for comparison: the minutes shown go up only once the band is m min above them
    def show(prev, raw):
        r = mins(raw)
        return r if prev is None or r <= prev or raw / 60 >= prev + m else prev
    return show


def reversals(vals):  # direction changes in a run of numbers; None breaks the run
    n, last, prev = 0, None, None
    for v in vals:
        if v is None or prev is None:
            last = None
        elif v != prev:
            n += last is not None and (v > prev) != last
            last = v > prev
        prev = v
    return n


def jitter(band, hold=None):
    held = on = rev = lo_rev = undone = changes = lied = 0
    by_len, by_eff = {k: [0, 0] for k in LENGTHS}, collections.defaultdict(lambda: [0, 0])
    for x in LONG:
        d, s, seq, lie = x['d'], loo(ALL, x['d']), [], False
        state = {'lo': None, 'hi': None}
        for t in range(MIN_SHOW, math.ceil(d), TICK):
            b = band(s, t)
            if not b or t >= b[1]:  # 'running · 7m'
                seq.append(None)
                state = {'lo': None, 'hi': None}
                continue
            lo, hi = b[0] - t, b[1] - t
            if hold:
                state = {'hi': hold(state['hi'], hi), 'lo': hold(state['lo'], lo) if lo >= 60 else None}
                h, l = state['hi'], state['lo']
            else:
                h, l = mins(hi), mins(lo) if lo >= 60 else None
            text = f'ETA <{h} min' if l is None or l >= h else f'ETA {l}-{h} min'
            ok = d - t <= h * 60  # as eta.ts hitRate: time left within the high end shown
            on += 1
            held += ok
            for row in (by_len[LENGTHS[0] if d <= 240 else LENGTHS[1] if d <= 390 else LENGTHS[2]],
                        by_eff[x.get('eff') and EFF_GROUP.get(x['eff'], 'other')]):
                row[0] += 1
                row[1] += ok
            lie |= h == 1 and d - t >= 120
            seq.append((t, h, l, text))
        lied += lie
        rev += reversals([c and c[1] for c in seq])
        lo_rev += reversals([c and c[2] for c in seq])
        for i, (prev, cur) in enumerate(zip(seq, seq[1:]), 1):
            if cur and prev:
                changes += cur[3] != prev[3]
                if cur[1] > prev[1]:  # undone: back to the old minutes or below within 60 s
                    undone += any(n and n[1] <= prev[1] for n in seq[i + 1:i + 7])
    m = on * TICK / 60
    return dict(held=held / on, rev=rev / m, lo_rev=lo_rev / m, undone=undone / m * 60, changes=changes / m, lied=lied / len(LONG),
                by_len={k: r[1] / r[0] for k, r in by_len.items() if r[0]},
                by_eff={k: r[1] / r[0] for k, r in by_eff.items() if r[0] >= 300})


EFF_GROUP = {'max': 'xhigh/max', 'xhigh': 'xhigh/max', 'high': 'high', 'medium': 'low/medium', 'low': 'low/medium'}
print("\nPart 1b: jitter, read off the text shown (held: time left within the high end shown, as eta.ts hitRate).\n"
      "reversals = times per minute on screen the high end (low end) changed direction; undone = climbs per hour on screen\n"
      "back to the old minutes or below within 60 s; changes = text changes per minute.\n")
print(f"{'rule':34} {'held':>4} {'reversals':>14} {'undone/h':>8} {'changes':>7} {'false <1':>8}   held by length | by effort")
for name, band, hold in (('B, 0.2.5-0.4.3', fresh, None),
                         *((f'B, smoothed +-{w} s' + ' (0.4.4)' * (w == 120), smoothed(w), None) for w in (60, 120, 180, 300)),
                         *((f'B, smoothed +-{w} s, start kept', smoothed(w, False), None) for w in (120, 180)),
                         ('B, climbs by 1 min (stateful)', fresh, climb_by(1))):
    r = jitter(band, hold)
    print(f"{name:34} {r['held']:4.0%} {r['rev']:7.2f} ({r['lo_rev']:4.2f}) {r['undone']:8.1f} {r['changes']:7.2f} {r['lied']:8.0%}   "
          + ' '.join(f"{v:.0%}" for v in r['by_len'].values()) + ' | '
          + ', '.join(f"{k} {v:.0%}" for k, v in sorted(r['by_eff'].items(), key=str)) + f" | at 60 s {label(band(ALL, 60), 60)}")
if DUR:
    sys.exit()  # Part 2 needs effort, model and project, which only Claude transcripts carry

# Part 2: signals known at runtime
EG = lambda x: {'max': 'xhigh/max', 'xhigh': 'xhigh/max', 'high': 'high', 'medium': 'low/medium',
                'low': 'low/medium'}.get(x['eff'], 'unknown')
PREV = lambda x: 'first' if x['prev'] is None else 'after a task over 60 s' if x['prev'] > 60 else 'after a short one'


def describe(key):
    G = collections.defaultdict(list)
    for x in T:
        G[key(x)].append(x['d'])
    for k, ds in sorted(G.items(), key=lambda kv: -len(kv[1])):
        l = sorted(d for d in ds if d > 60)
        tail = f", median of those {st.median(l):.0f} s, 75% {q(l, 0, .75):.0f} s" if len(l) >= 10 else ''
        print(f"    {k:18} {len(ds):3} tasks, {len(l):3} over 60 s ({len(l) / len(ds):3.0%}){tail}")


def pooled(x):  # B as shipped in 0.2.5-0.4.3, unsmoothed
    s = loo(ALL, x['d'])
    return lambda t: fresh(s, t)


def split(key):  # a separate history per group; the pooled one where the group runs out
    def m(x):
        g, s = sorted(y['d'] for y in T if y is not x and key(y) == key(x)), loo(ALL, x['d'])
        return lambda t: fresh(g, t) or fresh(s, t)
    return m


def scale(key):  # one shared history, a time factor per group: its median / the overall median, tasks over 60 s
    def m(x):
        o = [y for y in T if y is not x]
        med, fac = st.median(y['d'] for y in o if y['d'] > 60), collections.defaultdict(lambda: 1.0)
        for k in {key(y) for y in o}:
            l = [y['d'] for y in o if y['d'] > 60 and key(y) == k]
            if len(l) >= 10:  # thinner groups keep 1.0
                fac[k] = st.median(l) / med
        f, s = fac[key(x)], sorted(y['d'] / fac[key(y)] for y in o)
        return lambda t: (r := fresh(s, t / f)) and (r[0] * f, r[1] * f)
    return m


def subagent(x):  # in flight: the past tasks that had (or had not) spawned a subagent or workflow by now
    o, s = [y for y in T if y is not x], loo(ALL, x['d'])
    spawned = lambda y, t: y['agent_at'] is not None and y['agent_at'] <= t

    def b(t):
        g = sorted(y['d'] for y in o if y['d'] > t and spawned(y, t) == spawned(x, t))
        return (q(g, 0, LOW_P), q(g, 0, HIGH_P)) if len(g) >= MIN_HIST else fresh(s, t)
    return b


pin = lambda y, yh, p: max(p * (y - yh), (p - 1) * (y - yh))  # pinball loss


def evaluate(name, m):
    shown = held = 0
    widths, per, loss = [], collections.defaultdict(lambda: [0, 0, []]), [[0., 0.], [0., 0.]]  # [method, B][lo, hi]
    for x in LONG:
        bm, bp = m(x), pooled(x)
        for t in range(MIN_SHOW, math.ceil(x['d']), TICK):
            r, p = bm(t), bp(t)
            if not r:
                continue
            ok, w, g = r[1] >= x['d'], (r[1] - r[0]) / 60, per[EG(x)]
            shown += 1
            held += ok
            widths.append(w)
            g[0] += 1
            g[1] += ok
            g[2].append(w)
            if p:
                y = math.log(x['d'] - t)
                for i, pp in enumerate((LOW_P, HIGH_P)):
                    loss[0][i] += pin(y, math.log(r[i] - t), pp)
                    loss[1][i] += pin(y, math.log(p[i] - t), pp)
    sk = [1 - loss[0][i] / loss[1][i] for i in (0, 1)]
    eff = ', '.join(f"{k} {v[1] / v[0]:.0%} at {st.median(v[2]):.1f}" for k, v in sorted(per.items()) if v[0] >= 50)
    print(f"{name:24} held {held / shown:4.0%}, {st.median(widths):3.1f} min wide | skill vs B: low {sk[0]:+5.1%},"
          f" high {sk[1]:+5.1%} | by effort, held at min wide: {eff}")
    return held / shown


print(f"\nPart 2: signals known at runtime. Effort and model of each task's first request "
      f"({sum(x['eff'] is not None for x in T) / len(T):.0%} of tasks record an effort):")
describe(EG)
describe(lambda x: x['model'] or 'unknown')
med = st.median(x['d'] for x in LONG)
print('    time factor (median of tasks over 60 s / everyone\'s): ' + ', '.join(
    f"{k} {st.median(l) / med:.2f}" for k in ('high', 'xhigh/max', 'unknown') if len(l := [x['d'] for x in LONG if EG(x) == k]) >= 10))
print('\nWhat each would show at 1, 3 and 6 min elapsed (one shared history, scaled by effort):')
for name, b in (('everyone (B)', lambda t: fresh(ALL, t)), ('high', scale(EG)({'eff': 'high'})),
                ('xhigh/max', scale(EG)({'eff': 'xhigh'}))):
    print(f"    {name:12} " + ' | '.join(label(b(t), t) for t in (60, 180, 360)))
print("\nLeave-one-out. Skill = pinball loss on log(time left) against B on the same ticks, for the low end (50%) and\n"
      "the high end (75%); above 0 is better.")
b_held = evaluate('B, as shipped in 0.2.5', pooled)
assert abs(b_held - part1[RULES[1][0]][0]) < 1e-12, 'Part 1 and Part 2 disagree on B'
for name, m in (('split by effort', split(EG)), ('scale by effort', scale(EG)), ('split by model', split(lambda x: x['model'])),
                ('split by previous task', split(PREV)), ('scale by project', scale(lambda x: x['proj'])),
                ('split by slash command', split(lambda x: x['cmd'])), ('in flight: subagent yet', subagent)):
    if not (CODEX and name in ('split by slash command', 'in flight: subagent yet')):  # not in Codex rollouts
        evaluate(name, m)
