"""Can step progress (Task list done / total) give greg-eta an ETA that counts down? Replays main-thread tasks from
transcripts since the Task tools came on (2026-11-25), counting TaskCreate / TaskUpdate the way mod/hooks/register.tsx
does (per session, so a plan made in one prompt and finished in the next reads right). Each task over 60 s is ticked
every 10 s; where it has a plan with steps left and at least one step finished in this task, a step estimate of the
time left is compared with the elapsed band (0.2.5) on the same ticks. Factors are fit leave-one-task-out.
Run: python3 experiments/steps_replay.py"""
import bisect, glob, json, math, os, statistics as st, time
from datetime import datetime

SINCE = datetime(2026, 11, 25).timestamp()
MIN_SHOW, MIN_HIST, TICK, HI, LO = 60, 20, 10, .75, .5
SKIP = ('<local-command', '<system-reminder', '<task-notification')


def prompt_text(d, c):  # eta.ts promptText
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary'):
        return None
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c):
            return None
        c = ' '.join(b['text'] for b in c if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str))
    return c if isinstance(c, str) and c.strip() and not c.startswith(SKIP) else None


def tasks_of(path):
    """Tasks as eta.ts taskDurations keeps them (uninterrupted, unasked, gaps < 10 min), each with its step events
    [(s since start, done, total)] and done/total at its start. Times are wall clock from the transcript."""
    tasks, cur, created, completed = [], None, 0, set()
    for line in open(path, errors='ignore'):
        if '"api-request' in line[:120]:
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
            cur = dict(start=t, ev=[], intr=False, asked=False, steps=[], at0=(len(completed), created))
            continue
        if not cur:
            continue
        if p is not None:
            cur['intr'] = True
        if d.get('type') in ('user', 'assistant') and not d.get('isSidechain'):
            cur['ev'].append(t)
            for b in c if d['type'] == 'assistant' and isinstance(c, list) else ():
                if not (isinstance(b, dict) and b.get('type') == 'tool_use'):
                    continue
                n, i = b.get('name'), b.get('input') or {}
                cur['asked'] |= n == 'AskUserQuestion'
                if n == 'TaskCreate':
                    created += 1
                elif n == 'TaskUpdate' and i.get('taskId') and i.get('status') == 'completed':
                    completed.add(i['taskId'])
                elif n == 'TaskUpdate' and i.get('taskId') and i.get('status') == 'deleted':
                    created -= 1
                    completed.discard(i['taskId'])
                else:
                    continue
                cur['steps'].append((t - cur['start'], len(completed), created))
    if cur and time.time() - os.path.getmtime(path) > 600:  # a file written in the last 10 min may still be running
        tasks.append(cur)
    out = []
    for k in tasks:
        if not k['ev'] or k['intr'] or k['asked']:
            continue
        ev = sorted([k['start']] + k['ev'])
        if max((b - a for a, b in zip(ev, ev[1:])), default=0) < 600 and ev[-1] - k['start'] > 1:
            out.append(dict(d=ev[-1] - k['start'], steps=k['steps'], at0=k['at0'], start=k['start']))
    return out


files = [f for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')) if os.path.getmtime(f) >= SINCE]
T = [x for f in files for x in tasks_of(f) if x['start'] >= SINCE]
# The elapsed band's history as the mod loads it: newest transcripts until 600 tasks (no date cut)
ALL = []
for f in sorted(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')), key=os.path.getmtime, reverse=True):
    if len(ALL) >= 600:
        break
    ALL += [x['d'] for x in tasks_of(f)]
ALL.sort()
LONG = [x for x in T if x['d'] > MIN_SHOW]
PLAN = [x for x in LONG if x['steps']]


def q(s, p):  # eta.ts quantile
    s = sorted(s)
    return s[min(len(s) - 1, max(0, math.ceil(p * (len(s) + 1)) - 1))]


def band(t, d):  # eta.ts bounds, leave-one-out, as time left
    s = ALL[:]
    if d in s:
        s.remove(d)
    still = s[bisect.bisect_right(s, t):]
    return None if len(still) < MIN_HIST else (q(still, LO) - t, q(still, HI) - t)


def state(x, t):
    """(done in this task, left, s at last completion in this task) from the step events up to t, or None."""
    done0, _ = x['at0']
    seen = [e for e in x['steps'] if e[0] <= t]
    if not seen:
        return None
    _, done, total = seen[-1]
    k = done - done0
    last = max((e[0] for i, e in enumerate(seen) if e[1] > (seen[i - 1][1] if i else done0)), default=None)
    return k, total - done, last


def countdown(k, left, last, t):  # own pace so far x steps left, counting down from the last completion
    return left * last / k - (t - last)


RULES = {  # time left from steps at this tick, or None to show the elapsed band (0.2.5)
    'B  0.2.5: elapsed band only': lambda k, left, last, t: None,
    'S1 steps counting down, band otherwise': lambda k, left, last, t: max(0.0, countdown(k, left, last, t)),
    'S2 S1, band once the countdown runs out': lambda k, left, last, t: countdown(k, left, last, t) if countdown(k, left, last, t) > 0 else None,
    'S3 steps, flat between completions': lambda k, left, last, t: left * last / k,
}


def ticks(x):
    for t in range(MIN_SHOW, math.ceil(x['d']), TICK):
        yield t, x['d'] - t, state(x, t)


def raw(rule, x):
    """[(t, real left, step estimate or None)] for one task."""
    out = []
    for t, real, s in ticks(x):
        ok = s and s[0] >= 1 and s[1] >= 1 and s[2] is not None
        out.append((t, real, RULES[rule](*s, t) if ok else None))
    return out


def factor(pairs, p):
    """Smallest f with real <= f * est on a share p of the ticks (est floored at 30 s)."""
    r = sorted(real / max(est, 30) for _, real, est in pairs)
    return q(r, p) if r else None


mins = lambda s: max(1, math.floor(s / 60 + .5))
print(f"{len(files)} transcripts since 2026-11-25: {len(T)} tasks, {len(LONG)} over 60 s, {len(PLAN)} of those with Task "
      f"tool calls. Replayed: those {len(PLAN)} (the other tasks show the elapsed band either way).\n"
      "held = the high end shown covered the real end, over ticks showing a number. false <1 min = tasks that showed\n"
      "'ETA <1 min' with 2+ min left. climbs = times per task the high end shown went up. Factors leave-one-task-out.\n")
print(f"{'rule':42} {'held':>4} {'false <1 min':>12} {'climbs':>6} {'from steps':>10}  factors high/low (all tasks)")
for rule in RULES:
    R = {id(x): raw(rule, x) for x in PLAN}
    held = n = climbs = lied = stepped = ticks_n = 0
    for x in PLAN:
        rest = [p for y in PLAN if y is not x for p in R[id(y)] if p[2] is not None]
        fh, fl = factor(rest, HI), factor(rest, LO)
        last, lie = None, False
        for t, real, est in R[id(x)]:
            ticks_n += 1
            if est is not None:
                stepped += 1
                hi = fh * max(est, 30)
            else:
                b = band(t, x['d'])
                if not b:
                    last = None  # 'running · 7m'
                    continue
                hi = b[1]
            n += 1
            held += real <= hi
            lie |= hi < 90 and real >= 120  # status() rounds minutes: a high end under 90 s reads 'ETA <1 min'
            climbs += last is not None and mins(hi) > last
            last = mins(hi)
        lied += lie
    all_pairs = [p for x in PLAN for p in R[id(x)] if p[2] is not None]
    f = f"{factor(all_pairs, HI):.2f} / {factor(all_pairs, LO):.2f}" if all_pairs else '-'
    print(f"{rule:42} {held / n:4.0%} {lied:12} {climbs / len(PLAN):6.1f} {stepped / ticks_n:10.0%}  {f}")

wrap = [x['d'] - s[2] for x in PLAN for s in [state(x, x['d'])] if s and s[1] == 0 and s[0] >= 1 and s[2] is not None]
if wrap:
    print(f"\nall steps done -> task end: {len(wrap)} tasks, median {st.median(wrap):.0f} s, 75% {q(wrap, .75):.0f} s, "
          f"90% {q(wrap, .9):.0f} s")
