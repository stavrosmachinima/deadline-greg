"""Ask the agent instead of history? Each of the 600 tasks the mod loads (as in band_replay.py) goes to Claude Opus
(`claude -p`, no tools, no hooks or plugins, no transcript saved) with its prompt, the previous prompt in the session,
the project folder, model and effort; Claude answers the median and the times it is 75% and 90% sure the task is done
by. Scored against the real durations, next to history (leave-one-out) and a hybrid: the agent's median x history's
spread of actual / agent median. Up front on every task; in flight on tasks over 60 s, like greg-eta's band.
Part 3: can free signals (effort, prompt length, previous task) flag the tasks that run past 60 s as well as Opus?
Answers are cached by a hash in ~/.cache/deadline-greg/agent_eta.jsonl (no prompt text). Reruns drift as transcripts
grow, and new tasks get asked. Limit: a replay has no repo or earlier conversation, which the live agent would have.
Run: python3 experiments/agent_eta.py (ASK_MODEL=haiku asks Haiku instead, with its own cache)"""
import bisect, concurrent.futures as cf, glob, hashlib, json, math, os, re, statistics as st, subprocess, sys
from datetime import datetime

MIN_SHOW, MIN_HIST, LOW_P, HIGH_P, TARGET, TICK = 60, 20, .5, .75, 600, 10  # eta.ts, register.tsx (balanced)
SKIP = ('<local-command', '<system-reminder', '<task-notification')
EFFORT = re.compile(r'"output_config":\{[^{}]*?"effort":"(\w+)"')
MODEL = re.compile(r'"model":"(claude-[^"]+)"')
ASK = os.environ.get('ASK_MODEL', 'opus')  # ASK_MODEL=haiku python3 experiments/agent_eta.py
CACHE = os.path.expanduser('~/.cache/deadline-greg/agent_eta' + ('' if ASK == 'opus' else '_' + ASK) + '.jsonl')
SYS = ("You are the Claude Code agent about to work on the task below, on the user's own machine, in the project "
       "folder named. Before you start, estimate the wall-clock time from the user's prompt until you finish your "
       "reply: your thinking, every tool call (shell, file reads and edits, tests, subagents, web) and the final "
       "answer. Give the median and the times you are 75% and 90% sure you are done by, in seconds.")
SCHEMA = json.dumps({'type': 'object', 'required': ['p50_s', 'p75_s', 'p90_s'],
                     'properties': {k: {'type': 'number'} for k in ('p50_s', 'p75_s', 'p90_s')}})


def prompt_text(d, c):  # eta.ts promptText
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary'):
        return None
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c):
            return None
        c = ' '.join(b['text'] for b in c if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str))
    return c if isinstance(c, str) and c.strip() and not c.startswith(SKIP) else None


def tasks_of(path):  # band_replay.py tasks_of, keeping the prompt and the one before it
    tasks, cur, before = [], None, None
    for line in open(path, errors='ignore'):
        if '"api-request' in line[:120]:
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
            cur = dict(start=t, ev=[], ms=0, intr=False, asked=False, req=False, eff=None, model=None, p=p, before=before)
            before = p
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
            out.append(dict(d=round(dur, 1), eff=k['eff'], model=k['model'], p=k['p'], before=k['before'], prev=prev,
                            proj=os.path.basename(os.path.dirname(path)),
                            key=hashlib.sha1(f"{path}:{k['start']}".encode()).hexdigest()[:16]))
        prev = dur
    return out


def ask(x):
    msg = (f"Project folder: {x['proj']}\nModel: {x['model'] or 'unknown'}, effort: {x['eff'] or 'unknown'}\n"
           f"Previous prompt in this session: {(x['before'] or '(none: first prompt)')[:1500]}\n\n"
           f"The prompt to estimate:\n{x['p'][:6000]}")
    for _ in range(3):
        try:
            r = subprocess.run(['claude', '-p', '--model', ASK, '--effort', 'medium', '--safe-mode',
                                '--no-session-persistence', '--tools', '', '--strict-mcp-config', '--system-prompt', SYS,
                                '--json-schema', SCHEMA, '--output-format', 'json'],
                               input=msg, capture_output=True, text=True, timeout=300)
            o = json.loads(r.stdout)
            a = sorted(max(1., float(o['structured_output'][k])) for k in ('p50_s', 'p75_s', 'p90_s'))
            return dict(key=x['key'], a=a, cost=o.get('total_cost_usd', 0))
        except Exception:
            continue
    return None


os.makedirs(os.path.dirname(CACHE), exist_ok=True)
got = {}
if os.path.exists(CACHE):
    for line in open(CACHE):
        r = json.loads(line)
        got[r['key']] = r
CACHED = os.environ.get('CACHED_ONLY')  # CACHED_ONLY=1: only the tasks already asked, no new calls (the 2026-12-05 set)
files = sorted(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')), key=os.path.getmtime, reverse=True)
T = []
for f in files:  # register.tsx: newest first, stop once 600 tasks are in
    if len(T) >= TARGET:
        break
    T += [x for x in tasks_of(f) if not CACHED or x['key'] in got]
todo = [x for x in T if x['key'] not in got]
failed = 0
with cf.ThreadPoolExecutor(8) as ex, open(CACHE, 'a') as out:
    for i, r in enumerate(cf.as_completed([ex.submit(ask, x) for x in todo]), 1):
        if r.result():
            got[r.result()['key']] = r.result()
            out.write(json.dumps(r.result()) + '\n')
            out.flush()
        else:
            failed += 1
        if i % 50 == 0:
            print(f'  asked {i}/{len(todo)}', file=sys.stderr)
for x in T:
    x['a'] = got[x['key']]['a'] if x['key'] in got else None

E = [x for x in T if x['a']]
ALL = sorted(x['d'] for x in T)
LONG = [x for x in E if x['d'] > MIN_SHOW]
PS = (.5, .75, .9)
mins = lambda s: max(1, math.floor(s / 60 + .5))  # eta.ts mins (JS Math.round)
pin = lambda y, yh, p: max(p * (y - yh), (p - 1) * (y - yh))  # pinball loss


def q(s, p, k=0):  # eta.ts quantile, over s[k:] of a sorted list
    n = len(s) - k
    return s[k + min(n - 1, max(0, math.ceil(p * (n + 1)) - 1))]


def fresh(s, t):  # eta.ts bounds: (median, high end) of the past tasks still running at t
    k = bisect.bisect_right(s, t)
    return None if len(s) - k < MIN_HIST else (q(s, LOW_P, k), q(s, HIGH_P, k))


def loo(s, v):
    s = s[:]
    s.remove(v)
    return s


ratios = lambda x: sorted(y['d'] / y['a'][0] for y in E if y is not x)  # actual / agent median, the other tasks


def similar(x, n=100):  # durations of the n other tasks whose agent median is closest to this one's (log scale)
    g = math.log(x['a'][0])
    return sorted(y['d'] for y in sorted((y for y in E if y is not x), key=lambda y: abs(math.log(y['a'][0]) - g))[:n])


UP = {'history (all other tasks)': lambda x: [q(loo(ALL, x['d']), p) for p in PS],
      f'agent ({ASK} asked)': lambda x: x['a'],
      'hybrid (agent median x history)': lambda x: [x['a'][0] * q(r, p) for r in [ratios(x)] for p in PS],
      'history of 100 similar guesses': lambda x: [q(s, p) for s in [similar(x)] for p in PS]}


def up_front(xs):
    print(f"{'':32} {'held 75%':>8} {'held 90%':>8} {'90% x too wide':>14} {'median miss':>11} {'bias':>6} {'skill':>6}")
    base = None
    for name, m in UP.items():
        b, d = [m(x) for x in xs], [x['d'] for x in xs]
        loss = sum(pin(math.log(y), math.log(bb[i]), p) for bb, y in zip(b, d) for i, p in enumerate(PS))
        base = base or loss
        lr = [math.log(bb[0] / y) for bb, y in zip(b, d)]
        print(f"{name:32} {st.mean(bb[1] >= y for bb, y in zip(b, d)):8.0%} {st.mean(bb[2] >= y for bb, y in zip(b, d)):8.0%}"
              f" {st.median(bb[2] / y for bb, y in zip(b, d)):13.1f}x {math.exp(st.median(map(abs, lr))):10.1f}x"
              f" {math.exp(st.median(lr)):5.2f}x {1 - loss / base:+6.1%}")


def agent_raw(x):  # the agent's own range, counted from the prompt; nothing once its 75% time has passed
    return lambda t: (max(x['a'][0], t), x['a'][1]) if x['a'][1] > t else None


def band(x):  # greg-eta 0.2.5+ as shipped
    s = loo(ALL, x['d'])
    return lambda t: fresh(s, t)


def countdown(x):  # band_replay.py rule A, greg-eta 0.2.4: the first range, only shrinking; 'running' once passed
    s, shown = loo(ALL, x['d']), [None]
    def b(t):
        f = fresh(s, t)
        shown[0] = (min(shown[0][0], f[0]), min(shown[0][1], f[1])) if shown[0] and f else shown[0] or f
        return shown[0] if shown[0] and t < shown[0][1] else None
    return b


def band_044(x, w=120):  # eta.ts bounds since 0.4.4: the band averaged over elapsed t-w..t+w in 10 s steps
    s = loo(ALL, x['d'])
    def b(t):
        f = fresh(s, t)
        if not f:
            return None
        rs = [f]
        for k in range(TICK, w + 1, TICK):
            later = fresh(s, t + k)
            if not later or t - k < MIN_SHOW:
                break
            rs += [later, fresh(s, t - k)]
        return sum(r[0] for r in rs) / len(rs), sum(r[1] for r in rs) / len(rs)
    return b


def hybrid(x):  # the band over the other tasks' durations rescaled to this task's agent median
    g, s = x['a'][0], ratios(x)
    return lambda t: (r := fresh(s, t / g)) and (r[0] * g, r[1] * g)


def similar_band(x):  # the band over the 100 tasks with the closest agent median; the full band where it runs out
    s, b = similar(x), band(x)
    return lambda t: fresh(s, t) or b(t)


def in_flight(name, m):
    ticks = shown = held = lied = 0
    widths, loss = [], [[0., 0.], [0., 0.]]  # [method, band][low, high]
    for x in LONG:
        bm, bp, lie = m(x), band(x), False
        for t in range(MIN_SHOW, math.ceil(x['d']), TICK):
            ticks += 1
            r, p = bm(t), bp(t)
            if not r:
                continue
            shown += 1
            held += r[1] >= x['d']
            widths.append((r[1] - r[0]) / 60)
            lie |= mins(r[1] - t) == 1 and x['d'] - t >= 120
            if p:
                y = math.log(x['d'] - t)
                for i, pp in enumerate((LOW_P, HIGH_P)):
                    loss[0][i] += pin(y, math.log(max(r[i] - t, 1)), pp)
                    loss[1][i] += pin(y, math.log(p[i] - t), pp)
        lied += lie
    sk = [1 - loss[0][i] / loss[1][i] for i in (0, 1)]
    print(f"{name:32} held {held / shown:4.0%} | no number {1 - shown / ticks:4.0%} | {st.median(widths):4.1f} min wide"
          f" | false <1 min {lied / len(LONG):4.0%} | skill vs band: low {sk[0]:+6.1%}, high {sk[1]:+6.1%}")


cost = sum(got[x['key']].get('cost', 0) for x in E)
print(f"{len(T)} tasks, {len(E)} with an agent answer ({failed} failed this run), {len(LONG)} of those over 60 s. "
      f"Cost of the answers: ${cost:.2f} at list price.\n")
print("Up front. held = the real time was within the 75% / 90% time. x too wide = median of 90% time / real time.\n"
      "median miss = typical factor between the median given and the real time; bias above 1x = guesses too long.\n"
      "skill = pinball loss on log(time) at 50/75/90% against history; above 0 is better.\n")
print('All tasks:')
up_front(E)
print('\nTasks over 60 s (the ones greg-eta shows an ETA for; up front nobody knows that yet):')
up_front(LONG)
rho = st.correlation([x['a'][0] for x in E], [x['d'] for x in E], method='ranked')
rho_l = st.correlation([x['a'][0] for x in LONG], [x['d'] for x in LONG], method='ranked')
print(f"\nRank correlation of the agent's median with the real time: {rho:.2f} all tasks, {rho_l:.2f} over 60 s.")
print("\nIn flight, tasks over 60 s, every 10 s from 60 s (greg-eta's display). held = the high end covered the real end,\n"
      "over ticks with a number. false <1 min = tasks that showed 'ETA <1 min' with 2+ min left. skill = pinball on\n"
      "log(time left) against the band, on ticks where both show a number.\n")
for name, m in (('band (greg-eta 0.2.5-0.4.3)', band), ('band 0.4.4 (smoothed +-2 min)', band_044),
                ('countdown (0.2.4 rule A)', countdown), ('agent (its own range)', agent_raw),
                ('hybrid (band x agent median)', hybrid), ('band of 100 similar guesses', similar_band)):
    in_flight(name, m)

# Part 3: trivial or not, in the first minute. Can signals known for free at the prompt (effort, prompt length,
# previous task) flag the tasks that will run past 60 s as well as the agent's guess? Each set of signals is a logistic
# regression, 10-fold cross-validated. A flagged task would show an early range from 10 s: the band over the other
# flagged tasks still running (leave-one-out), until the normal band takes over at 60 s.
EG = {'low': 0, 'medium': 0, 'high': 1, 'xhigh': 2, 'max': 2}


def feats(x, use):
    f = []
    if 'effort' in use:
        f += [float(EG.get(x['eff']) == 1), float(EG.get(x['eff']) == 2), float(x['eff'] not in EG)]
    if 'length' in use:
        f.append(math.log(len(x['p'])))
    if 'previous' in use:
        f += [float(x['prev'] is not None and x['prev'] > MIN_SHOW), float(x['prev'] is None)]
    if ASK in use:
        f.append(math.log(x['a'][0]))
    return f


def cv_prob(use, k=10, iters=300):  # P(runs past 60 s) for each task, from a model fit on the other 9 folds
    X, y, p = [feats(x, use) for x in E], [x['d'] > MIN_SHOW for x in E], [0.] * len(E)
    for fold in range(k):
        tr = [i for i in range(len(E)) if i % k != fold]
        mu = [st.mean(X[i][c] for i in tr) for c in range(len(X[0]))]
        sd = [st.pstdev(X[i][c] for i in tr) or 1 for c in range(len(X[0]))]
        Z = [[1.] + [(v - m) / s for v, m, s in zip(r, mu, sd)] for r in X]
        w = [0.] * len(Z[0])
        for _ in range(iters):  # plain gradient descent on standardized features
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
    return sum((a > b) + .5 * (a == b) for a in pos for b in neg) / (len(pos) * len(neg))


def label(b, t):  # eta.ts status text, without the done-by clock
    if not b:
        return 'nothing'
    lo, hi = b[0] - t, b[1] - t
    return f'ETA <{mins(hi)} min' if lo < 60 or mins(lo) >= mins(hi) else f'ETA {mins(lo)}-{mins(hi)} min'


def first_minute(name, p, cut=.5):
    y = [x['d'] > MIN_SHOW for x in E]
    flag = [x for x, pp in zip(E, p) if pp >= cut]
    hit = sum(x['d'] > MIN_SHOW for x in flag)
    ticks = held = 0
    widths = []
    for x in flag:
        s = sorted(z['d'] for z in flag if z is not x)
        for t in range(TICK, min(math.ceil(x['d']), MIN_SHOW), TICK):
            r = fresh(s, t)
            if r:
                ticks += 1
                held += r[1] >= x['d']
                widths.append((r[1] - r[0]) / 60)
    at10 = label(fresh(sorted(x['d'] for x in flag), TICK), TICK) if flag else 'nothing'
    print(f"{name:26} {auc(p, y):5.2f} {len(flag) / len(E):8.0%} {hit / max(1, len(flag)):10.0%} {hit / sum(y):7.0%}"
          f" {held / max(1, ticks):11.0%} {st.median(widths) if widths else 0:9.1f}   {at10}")


print(f"\nPart 3: trivial or not in the first minute. {sum(x['d'] > MIN_SHOW for x in E)} of {len(E)} tasks "
      f"({st.mean(x['d'] > MIN_SHOW for x in E):.0%}) run past 60 s; effort is known for "
      f"{st.mean(x['eff'] in EG for x in E):.0%}.\n"
      "AUC = chance a task over 60 s scores above one under it (0.5 = coin). flagged = share of all tasks with\n"
      "P(past 60 s) >= 50%; precision = of those, share that ran past 60 s; recall = share of tasks over 60 s flagged.\n"
      "early held = the early range's high end covered the real end, ticks every 10 s from 10 s to 60 s on flagged tasks.\n")
print(f"{'signals':26} {'AUC':>5} {'flagged':>8} {'precision':>10} {'recall':>7} {'early held':>11} {'min wide':>9}   at 10 s")
for use in (('effort',), ('length',), ('previous',), ('effort', 'previous'), ('effort', 'length', 'previous'),
            (ASK,), ('effort', 'previous', ASK)):
    first_minute(' + '.join(use), cv_prob(use))
print("\nWithin one effort level (a user who never changes it gets no signal from effort). AUC of each score alone:")
for g, name in ((0, 'low/medium'), (1, 'high'), (2, 'xhigh/max')):
    G = [x for x in E if EG.get(x['eff']) == g]
    y = [x['d'] > MIN_SHOW for x in G]
    if 10 <= sum(y) < len(G):
        print(f"    {name:10} {len(G):3} tasks, {st.mean(y):3.0%} past 60 s | previous task over 60 s "
              f"{auc([float(x['prev'] is not None and x['prev'] > MIN_SHOW) for x in G], y):.2f}, prompt length "
              f"{auc([len(x['p']) for x in G], y):.2f}, {ASK} guess {auc([x['a'][0] for x in G], y):.2f}")
    else:
        print(f"    {name:10} {len(G):3} tasks, {sum(y)} past 60 s: too few to score")
