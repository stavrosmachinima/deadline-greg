"""First minute, free signals only (todo "Next" item 1): what would an early range for tasks flagged long buy over the
bare hourglass greg-eta shows before 60 s? Free signals = effort, prompt length, previous task in the session, all
known at the prompt in Claude Code, Codex and opencode. No model calls (agent_eta.py Part 3 has those).
Two histories, each the newest 600 tasks the mod loads: Claude Code transcripts (parsed as agent_eta.py) and Codex
rollouts (as mod/codex/rollout.ts). opencode is skipped: 220 prompts here, too few past 60 s.
A flagged task (P(past 60 s) >= 50%, 10-fold cross-validated logistic regression) shows from 10 s the band over the
other flagged tasks still running; at 60 s the normal band takes over. Run: python3 experiments/first_minute_flag.py"""
import bisect, glob, json, math, os, re, statistics as st
from datetime import datetime

MIN_SHOW, MIN_HIST, LOW_P, HIGH_P, TARGET, TICK = 60, 20, .5, .75, 600, 10  # eta.ts, register.tsx (balanced)
SKIP = ('<local-command', '<system-reminder', '<task-notification')
EFFORT = re.compile(r'"output_config":\{[^{}]*?"effort":"(\w+)"')
EG = {'low': 0, 'minimal': 0, 'medium': 0, 'high': 1, 'xhigh': 2, 'max': 2}
mins = lambda s: max(1, math.floor(s / 60 + .5))  # eta.ts mins (JS Math.round)


def prompt_text(d, c):  # eta.ts promptText
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary'):
        return None
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c):
            return None
        c = ' '.join(b['text'] for b in c if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str))
    return c if isinstance(c, str) and c.strip() and not c.startswith(SKIP) else None


def claude_tasks(path):  # agent_eta.py tasks_of, keeping only the free signals
    tasks, cur = [], None
    for line in open(path, errors='ignore'):
        if '"api-request' in line[:120]:
            if '"type":"api-request"' in line[:120] and cur and not cur['req']:
                e = EFFORT.search(line)
                cur.update(req=True, eff=e and e.group(1))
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
            cur = dict(start=t, ev=[], ms=0, intr=False, asked=False, req=False, eff=None, n=len(p))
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
            out.append(dict(d=round(dur, 1), eff=k['eff'], n=k['n'], prev=prev))
        prev = dur
    return out


SUBAGENT_TASKS = [0]  # tasks in subagent rollouts, left out here; mod/codex/rollout.ts still counts them


def codex_tasks(path):
    """rollout.ts codexDurations, plus effort (turn_context) and prompt length (the first user message that is not an
    injected <...> block; the user_message event is missing on ~2/3 of tasks). Subagent rollouts are skipped, as
    opencode skips child sessions and Claude Code skips sidechains."""
    out, cur, prev = [], None, None
    for line in open(path, errors='ignore'):
        if not any(k in line[:200] for k in ('"task_', '"turn_aborted"', '"turn_context"', '"session_meta"', '"role":"user"')):
            continue
        try:
            j = json.loads(line)
        except Exception:
            continue
        p = j.get('payload') or {}
        if j.get('type') == 'session_meta' and isinstance(p.get('source'), dict) and 'subagent' in p['source']:
            SUBAGENT_TASKS[0] += sum('"task_complete"' in l for l in open(path, errors='ignore'))
            return []
        if p.get('type') == 'task_started':
            cur = dict(skip=(p.get('turn_attribution') or {}).get('turn_trigger') == 'guardian_review', eff=None, n=None)
        elif j.get('type') == 'turn_context' and cur:
            cur['eff'] = p.get('effort')
        elif j.get('type') == 'response_item' and p.get('type') == 'message' and p.get('role') == 'user' and cur and cur['n'] is None:
            txt = ' '.join(b.get('text', '') for b in p.get('content') or [] if isinstance(b, dict))
            if txt.strip() and not txt.startswith('<'):
                cur['n'] = len(txt)
        elif p.get('type') == 'task_complete' and cur:
            d = p['duration_ms'] / 1000 if p.get('duration_ms') is not None else (p.get('completed_at') or 0) - (p.get('started_at') or 0)
            if d > 0 and not cur['skip']:
                out.append(dict(d=round(d, 1), eff=cur['eff'], n=cur['n'], prev=prev))
                prev = d
            cur = None
        elif p.get('type') == 'turn_aborted':
            cur = None
    return out


def newest(files, parse):  # register.tsx: newest first, stop once 600 tasks are in
    T = []
    for f in sorted(files, key=os.path.getmtime, reverse=True):
        if len(T) >= TARGET:
            break
        T += parse(f)
    return T


def q(s, p, k=0):  # eta.ts quantile, over s[k:] of a sorted list
    n = len(s) - k
    return s[k + min(n - 1, max(0, math.ceil(p * (n + 1)) - 1))]


def fresh(s, t):  # eta.ts bounds: (median, high end) of the past tasks still running at t
    k = bisect.bisect_right(s, t)
    return None if len(s) - k < MIN_HIST else (q(s, LOW_P, k), q(s, HIGH_P, k))


def label(b, t):  # eta.ts status text, without the done-by clock
    if not b:
        return 'bare hourglass'
    lo, hi = b[0] - t, b[1] - t
    return f'ETA <{mins(hi)} min' if lo < 60 or mins(lo) >= mins(hi) else f'ETA {mins(lo)}-{mins(hi)} min'


def feats(x, use):
    f = []
    if 'effort' in use:
        f += [float(EG.get(x['eff']) == 1), float(EG.get(x['eff']) == 2), float(x['eff'] not in EG)]
    if 'length' in use:
        f.append(math.log(1 + (x['n'] or 0)))
    if 'previous' in use:
        f += [float(x['prev'] is not None and x['prev'] > MIN_SHOW), float(x['prev'] is None)]
    return f


def cv_prob(E, use, k=10, iters=300):  # agent_eta.py cv_prob: P(runs past 60 s), model fit on the other 9 folds
    X, y, p = [feats(x, use) for x in E], [x['d'] > MIN_SHOW for x in E], [0.] * len(E)
    for fold in range(k):
        tr = [i for i in range(len(E)) if i % k != fold]
        mu = [st.mean(X[i][c] for i in tr) for c in range(len(X[0]))]
        sd = [st.pstdev(X[i][c] for i in tr) or 1 for c in range(len(X[0]))]
        Z = [[1.] + [(v - m) / s for v, m, s in zip(r, mu, sd)] for r in X]
        w = [0.] * len(Z[0])
        for _ in range(iters):
            g = [0.] * len(w)
            for i in tr:
                e = 1 / (1 + math.exp(-sum(a * b for a, b in zip(w, Z[i])))) - y[i]
                g = [gj + e * v for gj, v in zip(g, Z[i])]
            w = [a - .5 * b / len(tr) for a, b in zip(w, g)]
        for i in range(fold, len(E), k):
            p[i] = 1 / (1 + math.exp(-sum(a * b for a, b in zip(w, Z[i]))))
    return p


def auc(score, y):  # chance a task over 60 s scores above one under it (ties half)
    pos, neg = [s for s, t in zip(score, y) if t], [s for s, t in zip(score, y) if not t]
    return sum((a > b) + .5 * (a == b) for a in pos for b in neg) / (len(pos) * len(neg)) if pos and neg else float('nan')


def seen(E, flag):
    """What the user sees, per task. Early ticks 10..50 s on flagged tasks: the band over the other flagged tasks.
    Returns per long task (first number at, held on its early ticks, climb at the 60 s handover) and per short task
    how many early ticks showed a range before it ended."""
    allsorted = sorted(x['d'] for x in E)
    long_rows, short_shown = [], []
    for x, f in zip(E, flag):
        s = sorted(z['d'] for z, g in zip(E, flag) if g and z is not x) if f else []
        early = [(t, r) for t in range(TICK, min(math.ceil(x['d']), MIN_SHOW), TICK) if f and (r := fresh(s, t))]
        if x['d'] <= MIN_SHOW:
            short_shown.append(len(early))  # every early tick on a short task holds: the high end is past 60 s
            continue
        o = allsorted[:]
        o.remove(x['d'])
        band60 = fresh(o, MIN_SHOW)
        long_rows.append(dict(first=early[0][0] if early else None, held=[r[1] >= x['d'] for _, r in early],
                              climb=bool(early and band60 and mins(band60[1] - MIN_SHOW) > mins(early[-1][1][1] - early[-1][0]))))
    return long_rows, short_shown


def report(name, E):
    y = [x['d'] > MIN_SHOW for x in E]
    print(f"\n=== {name}: {len(E)} tasks, {st.mean(y):.0%} run past 60 s, effort known for "
          f"{st.mean(x['eff'] in EG for x in E):.0%}, prompt length for {st.mean(x['n'] is not None for x in E):.0%}")
    for g, lv in ((0, 'low/medium'), (1, 'high'), (2, 'xhigh/max')):
        G = [x for x in E if EG.get(x['eff']) == g]
        yg = [x['d'] > MIN_SHOW for x in G]
        if G and sum(yg) < 10:
            print(f"  {lv:10} {len(G):3} tasks ({len(G) / len(E):3.0%}), {sum(yg)} past 60 s: too few to score")
        elif G:
            print(f"  {lv:10} {len(G):3} tasks ({len(G) / len(E):3.0%}), {st.mean(yg):3.0%} past 60 s | within this level, "
                  f"AUC prompt length {auc([x['n'] or 0 for x in G], yg):.2f}, previous task over 60 s "
                  f"{auc([float(x['prev'] is not None and x['prev'] > MIN_SHOW) for x in G], yg):.2f}, "
                  f"length + previous (CV) {auc(cv_prob(G, ('length', 'previous')), yg):.2f}")
    print(f"\n  {'signals':26} {'AUC':>5} {'flagged':>8} {'precision':>10} {'long w/ early':>14} {'held, long':>11}"
          f" {'held, all':>10} {'short shown':>12} {'climb at 60 s':>14}   at 10 s / at 60 s")
    for use in (('effort',), ('effort', 'length', 'previous')):
        p = cv_prob(E, use)
        flag = [pp >= .5 for pp in p]
        L, S = seen(E, flag)
        got = [r for r in L if r['first'] is not None]
        hl = [h for r in got for h in r['held']]
        nf = sum(flag)
        prec = sum(f and t for f, t in zip(flag, y)) / max(1, nf)
        fs = sorted(x['d'] for x, f in zip(E, flag) if f)
        print(f"  {' + '.join(use):26} {auc(p, y):5.2f} {nf / len(E):8.0%} {prec:10.0%} {len(got) / len(L):14.0%}"
              f" {st.mean(hl) if hl else float('nan'):11.0%} {(sum(hl) + sum(S)) / max(1, len(hl) + sum(S)):10.0%}"
              f" {st.mean(n > 0 for n in S):12.0%}"
              f" {st.mean(r['climb'] for r in got) if got else float('nan'):14.0%}"
              f"   {label(fresh(fs, TICK), TICK)} / {label(fresh(sorted(x['d'] for x in E), MIN_SHOW), MIN_SHOW)}")


def load():  # the two histories: Claude Code transcripts, Codex rollouts
    return (newest(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')), claude_tasks),
            newest(glob.glob(os.path.expanduser('~/.codex/sessions/**/rollout-*.jsonl'), recursive=True), codex_tasks))


if __name__ == '__main__':  # first_minute_level.py imports the loaders
    CC, CX = load()
    print("Columns. AUC: chance a task past 60 s scores above one under it (0.5 = coin). flagged: share of tasks with\n"
          "P >= 50%. precision: of those, share past 60 s. long w/ early: share of tasks past 60 s that show a number from\n"
          "10 s instead of 60 s. held, long: early ticks on those tasks whose high end covered the real end (the bare\n"
          "hourglass makes no claim, so it never misses). held, all: the same over every early tick, short tasks included\n"
          "(the 75% the range is built for). short shown: share of tasks under 60 s that showed a range.\n"
          "climb at 60 s: long tasks whose shown high end (minutes left) goes up when the normal band takes over.")
    report('Claude Code', CC)
    report(f'Codex (user threads; {SUBAGENT_TASKS[0]} tasks in subagent rollouts left out)', CX)
