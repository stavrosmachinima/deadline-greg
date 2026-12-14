"""In flight: does the running agent know its time left better than greg-eta's band? For a pilot sample of the 175
tasks over 60 s in agent_eta.py's 2026-12-05 set, the transcript up to each checkpoint (60 s, 2, 4, 8 min, while the
task still runs) goes to Claude Opus (`claude -p`, no tools, no hooks or plugins, no session saved) as the agent's own
work so far; Opus answers the time left: median, 75% and 90%. Scored against greg-eta 0.4.4's band at the same
checkpoints: pinball skill on log(time left), 90% bootstrap interval over tasks, and the decision rule fixed before
the run (spec docs/superpowers/specs/2026-12-13-inflight-agent-eta-pilot-design.md, local only).
Limit: a colleague reading over the agent's shoulder. No hidden reasoning (most thinking blocks are stored without
text), no CLAUDE.md, no earlier turns beyond the previous prompt. Answers cached by hash only, in
~/.cache/deadline-greg/inflight_eta.jsonl.
Run: N=40 python3 experiments/inflight_eta.py  (DRY=1: sizes and one prompt, no calls; SELFTEST=1: render checks)
Stage 2: STAGE=at60 python3 experiments/inflight_eta.py: the 60 s answer only, on the 135 tasks the pilot left out,
the correction fixed from the pilot's 60 s answers; continue or abandon, no third way.
Stage 5: STAGE=fresh60: one ask at 60 s, widen-only, on the first 210 tasks over 60 s after the 2026-12-05 set;
waits (count only) until they exist. REHEARSE=1: the same scoring on the 175 old tasks from cache, not a result.
HOST=work STAGE=fresh60 (spec "Stage 5 amendment"): Stage 5's one look, run ON the work laptop: its newest 600+ tasks
as history (leave-one-out), 210 of them over 60 s (seed 13) as the test. Prints the counts only; GO=1 makes the calls.
No work transcript leaves that machine: only the printed numbers come back (DRY=1 prints a prompt: keep it there)."""
import bisect, concurrent.futures as cf, glob, hashlib, json, math, os, random, re, statistics as st, subprocess, sys, tempfile, uuid
from datetime import datetime, timezone

MIN_SHOW, MIN_HIST, LOW_P, HIGH_P, TARGET, TICK = 60, 20, .5, .75, 600, 10  # eta.ts, register.tsx (as agent_eta.py)
STAGE = os.environ.get('STAGE', 'pilot')
WORK = os.environ.get('HOST') == 'work'  # stage 5 on the work laptop: its own history, no 602 set
assert not WORK or STAGE == 'fresh60', 'HOST=work runs only STAGE=fresh60'
CKS = (60,) if STAGE in ('at60', 'fresh60') else (60, 120) if STAGE == 'fork' else (60, 120, 240, 480)  # checkpoints, s
SUF = ':fork' if STAGE == 'fork' else ''  # cache key suffix: fork answers never mix with replay answers
N = int(os.environ.get('N', 40))
CAP_PROMPT, CAP_CALL, CAP_OUT, BUDGET = 6000, 2000, 4000, 200_000  # characters
SKIP = ('<local-command', '<system-reminder', '<task-notification')
EFFORT = re.compile(r'"output_config":\{[^{}]*?"effort":"(\w+)"')
MODEL = re.compile(r'"model":"(claude-[^"]+)"')
UP_CACHE = os.path.expanduser('~/.cache/deadline-greg/agent_eta.jsonl')  # the up-front answers, 2026-12-05
CACHE = os.path.expanduser('~/.cache/deadline-greg/inflight_eta.jsonl')
SYS = ("You are the Claude Code agent working on the task below, on the user's own machine, and you are part way "
       "through it. The transcript shows what you have read, run and written so far. Estimate the wall-clock time "
       "from now until you finish your reply: the rest of your thinking, every tool call still to come (shell, file "
       "reads and edits, tests, subagents, web) and the final answer. Give the median and the times you are 75% and "
       "90% sure you are done by, in seconds from now.")
SCHEMA = json.dumps({'type': 'object', 'required': ['left_p50_s', 'left_p75_s', 'left_p90_s'],
                     'properties': {k: {'type': 'number'} for k in ('left_p50_s', 'left_p75_s', 'left_p90_s')}})


def prompt_text(d, c):  # agent_eta.py (eta.ts promptText)
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary'):
        return None
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c):
            return None
        c = ' '.join(b['text'] for b in c if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str))
    return c if isinstance(c, str) and c.strip() and not c.startswith(SKIP) else None


def tasks_of(path, want=frozenset()):  # agent_eta.py tasks_of; also keeps the records after the prompt for keys in want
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
            key = hashlib.sha1(f"{path}:{t}".encode()).hexdigest()[:16]
            cur = dict(start=t, ev=[], ms=0, intr=False, asked=False, req=False, eff=None, model=None, p=p, before=before,
                       key=key, recs=[] if key in want else None)
            before = p
            continue
        if not cur:
            continue
        if cur['recs'] is not None:
            cur['recs'].append((t, d))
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
                            proj=os.path.basename(os.path.dirname(path)), key=k['key'], path=path, recs=k['recs'],
                            start=k['start']))
        prev = dur
    return out


def clip(s, n):
    return s if len(s) <= n else s[:n] + f' [... {len(s) - n} more characters cut]'


def steps(start, t, d):  # one record as transcript lines the agent saw
    out, m = [], d.get('message') if isinstance(d.get('message'), dict) else {}
    c = m.get('content')
    for b in [{'type': 'text', 'text': c}] if isinstance(c, str) else c if isinstance(c, list) else ():
        k = b.get('type') if isinstance(b, dict) else None
        if k == 'text' and isinstance(b.get('text'), str) and b['text'].strip():
            out.append(('YOU: ' if d['type'] == 'assistant' else 'ADDED TO YOUR CONTEXT: ') + clip(b['text'], CAP_OUT))
        elif k == 'thinking' and isinstance(b.get('thinking'), str) and b['thinking'].strip():
            out.append('YOUR THINKING: ' + clip(b['thinking'], CAP_OUT))
        elif k == 'tool_use':
            out.append(f"TOOL CALL {b.get('name')}: " + clip(json.dumps(b.get('input'), ensure_ascii=False), CAP_CALL))
        elif k == 'tool_result':
            r = b.get('content')
            if isinstance(r, list):
                r = ' '.join(e.get('text', '') if e.get('type') == 'text' else f"[{e.get('type')}]" for e in r if isinstance(e, dict))
            out.append(f"TOOL RESULT{' (error)' if b.get('is_error') else ''}: " + clip(r if isinstance(r, str) else '', CAP_OUT))
    return [f'[+{t - start:.0f}s] {s}' for s in out]


def render(x, c):  # what the agent had seen c seconds in; nothing stamped later, no subagent records
    lines = [s for t, d in x['recs'] if t <= x['start'] + c and d.get('type') in ('user', 'assistant')
             and not d.get('isSidechain') for s in steps(x['start'], t, d)]
    keep, size = [], 0
    for s in reversed(lines):  # newest first, until the budget runs out
        if size + len(s) + 1 > BUDGET:
            break
        keep.append(s)
        size += len(s) + 1
    cut = len(lines) - len(keep)
    body = '\n'.join(([f'[... {cut} earlier steps cut ...]'] if cut else []) + keep[::-1]) or '(nothing yet)'
    return (f"Project folder: {x['proj']}\nModel: {x['model'] or 'unknown'}, effort: {x['eff'] or 'unknown'}\n"
            f"Previous prompt in this session: {(x['before'] or '(none: first prompt)')[:1500]}\n\n"
            f"The user's prompt:\n{x['p'][:CAP_PROMPT]}\n\nYou have been working on it for {c} s. What you have done "
            f"so far, oldest first (long output cut):\n{body}")


def blocks(d, kind):  # content blocks of one kind in a record
    b = d['message'].get('content') if isinstance(d.get('message'), dict) else None
    return [e for e in b if isinstance(e, dict) and e.get('type') == kind] if isinstance(b, list) else []


def cut(path, start, c):  # stage 4: the task's own records to start + c, as a live fork would see them
    out = []
    for line in open(path, errors='ignore'):
        try:
            d = json.loads(line)
            t = datetime.fromisoformat(d['timestamp'].replace('Z', '+00:00')).timestamp()
        except Exception:
            continue
        if t > start + c:
            break
        if t < start or d.get('isSidechain') or not out and prompt_text(d, d['message'].get('content')) is None:
            continue
        out.append((t, d))
    while len(out) > 1 and not any(blocks(out[-1][1], k) for k in ('tool_use', 'tool_result', 'text')):
        out.pop()  # thinking with nothing after it yet, or a bookkeeping record: not a place a resume can end
    if not out:
        return []
    done = {e.get('tool_use_id') for _, d in out for e in blocks(d, 'tool_result')}
    running = [(e['id'], t) for t, d in out for e in blocks(d, 'tool_use') if e.get('id') not in done]
    recs = [dict(out[0][1], parentUuid=None)] + [d for _, d in out[1:]]
    if running:  # a tool call still running at the checkpoint: a stand-in result, so the call stays in view
        last = recs[-1]
        recs.append(dict(
            type='user', uuid=str(uuid.uuid4()), parentUuid=last.get('uuid'), isSidechain=False, userType='external',
            timestamp=datetime.fromtimestamp(start + c, tz=timezone.utc).isoformat().replace('+00:00', 'Z'),
            **{k: last[k] for k in ('sessionId', 'cwd', 'version', 'gitBranch') if k in last},
            message=dict(role='user', content=[
                dict(type='tool_result', tool_use_id=i, content=f'[Still running at this ETA check: started '
                     f'{start + c - t:.0f} s ago, no result yet.]') for i, t in running])))
    return recs


def home(path):  # the folder the session started in: its slug names the session file's folder, and resume looks there
    want = os.path.basename(os.path.dirname(path))
    for line in open(path, errors='ignore'):
        try:
            cwd = json.loads(line).get('cwd')
        except Exception:
            continue
        if cwd and re.sub(r'[^A-Za-z0-9]', '-', cwd) == want:
            return cwd


def nudge(rows, b=None):  # stage 3. rows (z, r) = log(guess / band median left), log(real / band median left)
    if b is None:
        mz, mr = st.fmean(z for z, _ in rows), st.fmean(r for _, r in rows)
        sxx = sum((z - mz) ** 2 for z, _ in rows)
        b = sum((z - mz) * (r - mr) for z, r in rows) / sxx if sxx else 0.
    return b, sorted(r - b * z for z, r in rows)


def selftest():
    s0 = 1000.
    rec = lambda dt, typ, content, **kw: (s0 + dt, dict(type=typ, message=dict(content=content), **kw))
    x = dict(proj='p', model=None, eff=None, before=None, p='fix it', start=s0, recs=[
        rec(10, 'assistant', [{'type': 'tool_use', 'name': 'Read', 'input': {'file_path': 'a.py'}}]),
        rec(20, 'user', [{'type': 'tool_result', 'content': 'x' * 10_000}]),
        rec(30, 'assistant', [{'type': 'text', 'text': 'SIDE'}], isSidechain=True),
        rec(60, 'assistant', [{'type': 'text', 'text': 'AT THE CUT'}]),
        rec(70, 'assistant', [{'type': 'text', 'text': 'FUTURE'}])])
    s = render(x, 60)
    assert 'FUTURE' not in s and 'SIDE' not in s and 'AT THE CUT' in s, s
    assert '[+10s] TOOL CALL Read: {"file_path": "a.py"}' in s and '[+20s] TOOL RESULT: ' in s
    assert '6000 more characters cut' in s and len(s) < 5000, len(s)
    x['recs'] = [rec(i, 'user', [{'type': 'tool_result', 'content': f'R{i} ' + 'y' * 5000}]) for i in range(100)]
    s = render(x, 60)
    assert 'earlier steps cut' in s and 'R60 ' in s and 'R0 ' not in s and 'R61 ' not in s and len(s) < BUDGET + 3000
    b, e = nudge([(z, .5 * z + 1) for z in (-1, 0, 2, 3)])
    assert b == .5 and e == [1.] * 4, (b, e)
    assert nudge([(1, 3), (2, 1)], b=0.) == (0., [1, 3])
    assert nudge([(1, 3), (1, 1)]) == (0., [1, 3])  # z all equal: no slope, no error
    iso = lambda dt: datetime.fromtimestamp(s0 + dt, tz=timezone.utc).isoformat()
    row = lambda dt, u, typ, content, **kw: dict(type=typ, timestamp=iso(dt), uuid=u, message=dict(content=content), **kw)
    tool = lambda name, i: [{'type': 'tool_use', 'id': i, 'name': name, 'input': {}}]
    res = lambda i, out: [{'type': 'tool_result', 'tool_use_id': i, 'content': out}]
    rows = [row(-100, 'e', 'user', 'earlier prompt'), row(0, 'p', 'user', 'fix it', parentUuid='e'),
            row(5, 'a1', 'assistant', tool('Read', 'u1')), row(20, 'r1', 'user', res('u1', 'ok')),
            row(25, 's', 'assistant', [{'type': 'text', 'text': 'side'}], isSidechain=True),
            row(40, 'th', 'assistant', [{'type': 'thinking', 'thinking': '', 'signature': 'x'}]),
            row(50, 'a2', 'assistant', [{'type': 'text', 'text': 'now'}]), row(55, 'a3', 'assistant', tool('Bash', 'u2')),
            row(70, 'r2', 'user', res('u2', 'late'))]
    with tempfile.NamedTemporaryFile('w', suffix='.jsonl') as f:
        f.writelines(json.dumps(d) + '\n' for d in rows)
        f.flush()
        k = cut(f.name, s0, 60)  # Bash still running: kept, with a stand-in result
        assert [d['uuid'] for d in k[:-1]] == ['p', 'a1', 'r1', 'th', 'a2', 'a3'] and k[0]['parentUuid'] is None, k
        assert k[-1]['parentUuid'] == 'a3' and k[-1]['message']['content'][0]['tool_use_id'] == 'u2', k[-1]
        assert 'started 5 s ago' in k[-1]['message']['content'][0]['content'], k[-1]
        assert [d['uuid'] for d in cut(f.name, s0, 45)] == ['p', 'a1', 'r1']  # thinking with nothing after it: dropped
        assert [d['uuid'] for d in cut(f.name, s0, 30)] == ['p', 'a1', 'r1']
        k = cut(f.name, s0, 10)  # the first tool call still running: prompt, call, stand-in
        assert [d['uuid'] for d in k[:2]] == ['p', 'a1'] and k[2]['message']['content'][0]['tool_use_id'] == 'u1', k
    with tempfile.TemporaryDirectory() as t:
        f = os.path.join(t, '-a-b-c', 's.jsonl')  # the slug turns _ into - too
        os.mkdir(os.path.dirname(f))
        open(f, 'w').writelines(json.dumps(dict(cwd=w)) + '\n' for w in ('/a/b_c/sub', '/a/b_c', '/x'))
        assert home(f) == '/a/b_c', home(f)
    print('selftest ok')


if os.environ.get('SELFTEST'):
    selftest()
    sys.exit()

FRESH_N, FRESH_B, FRESH_Q75 = 210, 0.487761145193219, 0.587827786778051  # stage 5, frozen 2026-12-13: never refit
# The 2026-12-05 task set: agent_eta.py with CACHED_ONLY=1 (newest files first, only tasks with an up-front answer)
up = {}
for line in () if WORK else open(UP_CACHE):  # work laptop: no up-front answers, every task of the newest files counts
    r = json.loads(line)
    up[r['key']] = r['a']
T = []
for f in sorted(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')), key=os.path.getmtime, reverse=True):
    if len(T) >= TARGET and (not WORK or sum(x['d'] > MIN_SHOW for x in T) >= FRESH_N):  # work: room for 210 tests
        break
    T += [x for x in tasks_of(f) if WORK or x['key'] in up]
ALL = sorted(x['d'] for x in T)
LONG = sorted((x for x in T if x['d'] > MIN_SHOW), key=lambda x: x['key'])
assert WORK or (len(T), len(LONG)) == (602, 175), f'task set changed: {len(T)} tasks, {len(LONG)} over 60 s'
order = LONG[:]
random.Random(13).shuffle(order)  # a prefix of one shuffle, so N=80 keeps the first 40
pick = order[40:] if STAGE == 'at60' else order if STAGE == 'nudge' else order[:N]
if STAGE == 'fork':  # thinking signatures only resume on the model that wrote them
    pick = [x for x in pick if x['model'] == 'claude-opus-5-5']
EIGHTY = {x['key'] for x in order[:80]}  # stage 3: the tasks with answers past 60 s


def q(s, p, k=0):  # eta.ts quantile, over s[k:] of a sorted list
    n = len(s) - k
    return s[k + min(n - 1, max(0, math.ceil(p * (n + 1)) - 1))]


def fresh(s, t, hp=None):  # eta.ts bounds: (median, high end) of the past tasks still running at t
    k = bisect.bisect_right(s, t)
    return None if len(s) - k < MIN_HIST else (q(s, LOW_P, k), q(s, hp or HIGH_P, k))


def loo(s, v):
    s = s[:]
    s.remove(v)
    return s


def band(x, t, w=120, hp=None):  # agent_eta.py band_044: eta.ts bounds since 0.4.4, averaged over elapsed t-w..t+w
    s = ALL if x.get('fresh') else loo(ALL, x['d'])  # a stage 5 task is not in the history
    f = fresh(s, t, hp)
    if not f:
        return None
    rs = [f]
    for k in range(TICK, w + 1, TICK):
        later = fresh(s, t + k, hp)
        if not later or t - k < MIN_SHOW:
            break
        rs += [later, fresh(s, t - k, hp)]
    return sum(r[0] for r in rs) / len(rs), sum(r[1] for r in rs) / len(rs)


REHEARSE = STAGE == 'fresh60' and bool(os.environ.get('REHEARSE'))
if STAGE == 'fresh60':  # the first FRESH_N tasks over 60 s after the 2026-12-05 set, one look
    if REHEARSE:
        pick = order
    elif WORK:  # the work laptop's own tasks, band leave-one-out like the 175 old ones; one look
        have = [x for x in order if band(x, MIN_SHOW)]
        pick = have[:FRESH_N]
        print(f"Work laptop: history {len(T)} tasks from {datetime.fromtimestamp(min(x['start'] for x in T)):%Y-%m-%d}, "
              f"{len(LONG)} over 60 s, {len(have)} with a band at 60 s; need {FRESH_N}.")
        if len(have) < FRESH_N or not os.environ.get('GO'):
            print('Nothing asked, nothing scored.' + (' GO=1 runs the one look (~$10-17).' if len(have) >= FRESH_N else ''))
            sys.exit()
    else:
        last = max(x['start'] for x in T)
        new = sorted((dict(x, fresh=True) for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl'))
                      if os.path.getmtime(f) > last for x in tasks_of(f) if x['start'] > last and x['d'] > MIN_SHOW),
                     key=lambda x: x['start'])
        new = [x for x in new if band(x, MIN_SHOW)]
        if len(new) < FRESH_N:
            print(f"Stage 5 waits: {len(new)} of {FRESH_N} tasks over 60 s since "
                  f"{datetime.fromtimestamp(last):%Y-%m-%d}. Nothing asked, nothing scored.")
            sys.exit()
        pick = new[:FRESH_N]

want = {x['key'] for x in pick}
for f in {x['path'] for x in pick}:
    for y in tasks_of(f, want):
        if y['key'] in want:
            next(x for x in pick if x['key'] == y['key'])['recs'] = y['recs']
jobs = [(x, c) for x in pick for c in CKS if x['d'] > c and band(x, c)  # only where the band has a number to beat
        and (STAGE != 'nudge' or c == 60 or x['key'] in EIGHTY)]


def ask(x, c):
    for _ in range(3):
        try:
            r = subprocess.run(['claude', '-p', '--model', 'opus', '--effort', 'medium', '--safe-mode',
                                '--no-session-persistence', '--tools', '', '--strict-mcp-config', '--system-prompt', SYS,
                                '--json-schema', SCHEMA, '--output-format', 'json'],
                               input=render(x, c), capture_output=True, text=True, timeout=300)
            o = json.loads(r.stdout)
            a = sorted(max(1., float(o['structured_output'][k])) for k in ('left_p50_s', 'left_p75_s', 'left_p90_s'))
            return dict(key=f"{x['key']}:{c}", a=a, cost=o.get('total_cost_usd', 0))
        except Exception:
            continue
    return None


FORK_Q = ("[ETA check, not a new task] Pause for a moment: do not call any tool and do not continue the work. Estimate "
          "the wall-clock time from now until you finish your reply to my request above: the rest of your thinking, every "
          "tool call still to come (shell, file reads and edits, tests, subagents, web) and the final answer. Give the "
          "median and the times you are 75% and 90% sure you are done by, in seconds from now.")
MADE = []  # cut copies written under ~/.claude/projects; each is removed right after its call


def ask_fork(x, cs):  # stage 4: resume a cut copy (task only) at each checkpoint in turn, so the later one reads the cache
    res, sid = [], str(uuid.uuid4())  # one session id per task: the system prompt carries it, so the cache needs it fixed
    for c in cs:
        recs, r = cut(x['path'], x['start'], c), None
        cwd = recs and home(x['path'])
        dst = os.path.join(os.path.dirname(x['path']), sid + '.jsonl')
        try:
            if cwd and os.path.isdir(cwd):
                MADE.append(dst)
                with open(dst, 'w') as f:
                    f.writelines(json.dumps(dict(d, sessionId=sid) if 'sessionId' in d else d) + '\n' for d in recs)
                for _ in range(3):
                    try:
                        o = json.loads(subprocess.run(
                            ['claude', '-p', '--resume', sid, '--fork-session', '--no-session-persistence', '--model',
                             x['model'], '--effort', x['eff'] or 'high', '--settings', '{"disableAllHooks": true}',
                             '--strict-mcp-config', '--json-schema', SCHEMA, '--output-format', 'json', FORK_Q],
                            cwd=cwd, capture_output=True, text=True, timeout=600).stdout)
                        a = sorted(max(1., float(o['structured_output'][k])) for k in ('left_p50_s', 'left_p75_s', 'left_p90_s'))
                        r = dict(key=f"{x['key']}:{c}:fork", a=a, cost=o.get('total_cost_usd', 0))
                        break
                    except Exception:
                        continue
        finally:
            if os.path.exists(dst):
                os.remove(dst)
        res.append(r)
    return res


if os.environ.get('DRY'):
    sizes = sorted(len(render(x, c)) for x, c in jobs)
    print(f'{len(pick)} tasks, {len(jobs)} calls; message characters p50 {sizes[len(sizes) // 2]:,}, '
          f'p90 {sizes[int(len(sizes) * .9)]:,}, max {sizes[-1]:,}, total {sum(sizes):,} (~{sum(sizes) // 4:,} tokens)')
    print(f"Nothing written yet at the checkpoint: {sum('(nothing yet)' in render(x, c) for x, c in jobs)} calls")
    x = min(pick, key=lambda x: len(render(x, 60)))
    print('\n--- shortest message at 60 s ---\n' + render(x, 60)[:3000])
    sys.exit()

got = {}
if os.path.exists(CACHE):
    for line in open(CACHE):
        r = json.loads(line)
        got[r['key']] = r
FIXED = STAGE == 'at60' and sorted((y['d'] - 60) / got[f"{y['key']}:60"]['a'][0] for y in order[:40])
todo, failed = [(x, c) for x, c in jobs if f"{x['key']}:{c}{SUF}" not in got], 0
assert STAGE != 'nudge' or not todo, f'stage 3 makes no calls, but {len(todo)} answers are missing'
os.makedirs(os.path.dirname(CACHE), exist_ok=True)  # a new machine (the work laptop) has no cache folder yet
with cf.ThreadPoolExecutor(8) as ex, open(CACHE, 'a') as out:
    units = ([(x, [c for y, c in todo if y is x]) for x in {y['key']: y for y, _ in todo}.values()] if STAGE == 'fork'
             else [(x, [c]) for x, c in todo])
    fn = ask_fork if STAGE == 'fork' else lambda x, cs: [ask(x, cs[0])]
    for i, fut in enumerate(cf.as_completed([ex.submit(fn, x, cs) for x, cs in units]), 1):
        for r in fut.result():
            if r:
                got[r['key']] = r
                out.write(json.dumps(r) + '\n')
                out.flush()
            else:
                failed += 1
        if i % 10 == 0:
            print(f'  asked {i}/{len(units)}', file=sys.stderr)
assert not [f for f in MADE if os.path.exists(f)], 'a cut copy was left under ~/.claude/projects'

# Score at the checkpoints: (task, checkpoint, answer, band) where both have a number
P = [(x, c, got[f"{x['key']}:{c}{SUF}"]['a'], band(x, c)) for x, c in jobs if f"{x['key']}:{c}{SUF}" in got]
pin = lambda y, yh, p: max(p * (y - yh), (p - 1) * (y - yh))  # pinball loss

if STAGE == 'fresh60':  # stage 5 scoring, rule in the spec: widen-only against the band set to the same width
    mins = lambda s: max(1, math.floor(s / 60 + .5))  # eta.ts mins (JS Math.round)
    left = lambda y, t: max(band(y, t)[0] - t, 1)
    rows = [(math.log(got[f"{y['key']}:60"]['a'][0] / left(y, 60)), math.log((y['d'] - 60) / left(y, 60)))
            for y in LONG if f"{y['key']}:60" in got and band(y, 60)]
    if not WORK and len(rows) == 175:  # the frozen numbers are the full fit on the 175 replay answers at 60 s
        b, e = nudge(rows)
        assert abs(b - FRESH_B) < 1e-12 and abs(q(e, HIGH_P) - FRESH_Q75) < 1e-12, (b, q(e, HIGH_P))
    A = {x['key']: a for x, c, a, _ in P}
    tag = ('REHEARSAL on the 175 old tasks, from cache: NOT A RESULT' if REHEARSE
           else 'work laptop, the one look' if WORK else 'fresh tasks')
    print(f"Stage 5, one ask at 60 s, widen-only ({tag}): {len(A)} of {len(pick)} tasks answered, {failed} calls "
          f"failed this run; started {datetime.fromtimestamp(min(x['start'] for x in pick)):%Y-%m-%d} to "
          f"{datetime.fromtimestamp(max(x['start'] for x in pick)):%Y-%m-%d}. Cost of the answers: "
          f"${sum(got[f'{k}:60']['cost'] for k in A):.2f} at list price.")
    if len(A) < len(pick):
        print('No decision: some answers are missing. Run again to fill them.')
        sys.exit()

    def run(m):  # m = 'widen' or a band top end. {task: (held ticks, ticks with a number, false <1 min)}, median width
        per, widths = {}, []
        for x in pick:
            z, h, n, lie = math.log(A[x['key']][0] / left(x, 60)), 0, 0, False
            for t in range(MIN_SHOW, math.ceil(x['d']), TICK):
                f = band(x, t, hp=None if m == 'widen' else m)
                if not f:
                    continue
                hi = max(f[1], t + max(f[0] - t, 1) * math.exp(FRESH_B * z + FRESH_Q75)) if m == 'widen' else f[1]
                n, h, lie = n + 1, h + (hi >= x['d']), lie or (mins(hi - t) == 1 and x['d'] - t >= 120)
                widths.append((hi - f[0]) / 60)
            per[x['key']] = (h, n, lie)
        return per, st.median(widths)

    W, ww = run('widen')
    B0, w0 = run(HIGH_P)
    best = None
    for i in range(41):  # the top end whose width is closest to widen-only's; width only, never held
        Bp, wp = run(.75 + .005 * i)
        if best is None or abs(wp - ww) < abs(best[2] - ww):
            best = (.75 + .005 * i, Bp, wp)
        if wp > ww:
            break
    hp, BM, wm = best
    ks = [k for k in W if W[k][1]]
    held = lambda D, ks: sum(D[k][0] for k in ks) / sum(D[k][1] for k in ks)
    lied = lambda D: sum(D[k][2] for k in ks) / len(ks)
    edge = lambda ks: held(W, ks) - held(BM, ks)
    rng = random.Random(13)
    bs = sorted(edge([rng.choice(ks) for _ in ks]) for _ in range(2000))
    lo, hi = bs[100], bs[1899]
    for name, D, w in ((f'band 0.4.4 (top end {HIGH_P:.0%})', B0, w0), (f'band, top end {hp:.1%} (same width)', BM, wm),
                       ('widen-only, one ask at 60 s', W, ww)):
        print(f"  {name:34} held {held(D, ks):5.1%} | {w:4.1f} min wide | false <1 min {lied(D):4.0%}")
    print(f"Edge at the same width: {edge(ks):+.1%} (90% interval {lo:+.1%} to {hi:+.1%}) on {len(ks)} tasks")
    ok = lo > 0 and lied(W) <= lied(B0)
    print(f"Decision (rule frozen 2026-12-13): {'PASS: worth building as an opt-in cautious mode, off by default' if ok else 'DROP for good'}"
          + (' [rehearsal: ignore]' if REHEARSE else ''))
    sys.exit()


def loss(x, c, r):  # r = (low, high) as total times, like the band
    y = math.log(x['d'] - c)
    return sum(pin(y, math.log(max(r[i] - c, 1)), p) for i, p in ((0, LOW_P), (1, HIGH_P)))


def raw(x, c, a):
    return c + a[0], c + a[1]


def cal_ratios(x):  # real / guessed time left at the other tasks' checkpoints; stage 2: fixed from the pilot
    return FIXED or sorted((y['d'] - c) / a[0] for y, c, a, _ in P if y is not x)


def calibrated(x, c, a):
    r = cal_ratios(x)
    return c + a[0] * q(r, LOW_P), c + a[0] * q(r, HIGH_P)


def nudged(x, c, a, b=None):  # stage 3: band median left x the agent's guess to the power b, fit without task x
    if (x['key'], b) not in FITS:
        FITS[x['key'], b] = nudge([zr(y, cc, aa)[:2] for y, cc, aa, _ in P if y is not x], b)
    bb, e = FITS[x['key'], b]
    B, z = zr(x, c, a)[2], zr(x, c, a)[0]
    return c + B * math.exp(bb * z + q(e, LOW_P)), c + B * math.exp(bb * z + q(e, HIGH_P))


def zr(x, c, a):  # (z, r, band median time left) of one answer
    B = max(band(x, c)[0] - c, 1)
    return math.log(a[0] / B), math.log((x['d'] - c) / B), B


FITS = {}
control = lambda x, c, a: nudged(x, c, a, b=0.)  # no agent: the band refit on these tasks


def skill(m, boot=2000, base=None, cs=CKS):  # 1 - m's loss / base's (default the band) summed over tasks, 90% interval
    per = {}
    for x, c, a, b in P:
        if c not in cs:
            continue
        la, lb = per.get(x['key'], (0., 0.))
        per[x['key']] = la + loss(x, c, m(x, c, a)), lb + loss(x, c, base(x, c, a) if base else b)
    v = list(per.values())
    sk = lambda vs: 1 - sum(a for a, _ in vs) / sum(b for _, b in vs)
    rng = random.Random(13)
    bs = sorted(sk([rng.choice(v) for _ in v]) for _ in range(boot))
    return sk(v), bs[int(boot * .05)], bs[int(boot * .95) - 1]


assert skill(lambda x, c, a: band(x, c), boot=10)[0] == 0  # self-check: the band against itself

cost = sum(got[f"{x['key']}:{c}{SUF}"].get('cost', 0) for x, c, _, _ in P)
print(f"{'Stage 4, fork of the real session, task only' if SUF else 'Stage 3, nudge, no new calls' if STAGE == 'nudge' else 'Stage 2, 60 s only' if FIXED else 'Pilot'}: {len(pick)} of the {len(LONG)} tasks over 60 s (seed 13), {len(P)} checkpoint answers "
      f"({failed} calls failed this run). Cost of the answers: ${cost:.2f} at list price.")
print('Checkpoints answered: ' + ', '.join(f"{c} s {sum(1 for _, cc, _, _ in P if cc == c)}" for c in CKS) + '\n')
print('Primary (decides): skill = 1 - pinball loss on log(time left) at the median and 75%, against greg-eta 0.4.4\n'
      'at the same checkpoints; 90% interval from 2000 resamples of the tasks. Above 0 is better than the band.\n')
res = {}
METHODS = (('agent, its own range', raw), ('agent median x spread of the others', calibrated))
if STAGE in ('nudge', 'fork'):
    METHODS += (('band nudged by the agent', nudged), ('control: band refit, no agent', control))
for name, m in METHODS:
    res[name] = skill(m)
    print(f"{name:38} skill {res[name][0]:+6.1%}   90% interval {res[name][1]:+6.1%} to {res[name][2]:+6.1%}")
go = [n for n, (pt, lo, _) in res.items() if pt >= .10 and lo > 0]
if STAGE in ('nudge', 'fork'):
    vs = skill(nudged, base=control)
    print(f"{'nudged against the control':38} skill {vs[0]:+6.1%}   90% interval {vs[1]:+6.1%} to {vs[2]:+6.1%}")
    print(f"slope b on all answers: {nudge([zr(x, c, a)[:2] for x, c, a, _ in P])[0]:.2f} (0 = ignore the agent, 1 = trust it)")
    for c in CKS:
        k = sum(1 for _, cc, _, _ in P if cc == c)
        print(f"  {c:3} s, {k:3} answers: nudged {skill(nudged, cs=(c,))[0]:+6.1%} | control {skill(control, cs=(c,))[0]:+6.1%}"
              f" | own range {skill(raw, cs=(c,))[0]:+6.1%}  (not deciding)")
    ok = 'band nudged by the agent' in go and vs[1] > 0
if SUF:
    rp = skill(raw, base=lambda x, c, a: raw(x, c, got[f"{x['key']}:{c}"]['a']))  # the replay's answer, same task and checkpoint
    print(f"{'fork against the replay (own ranges)':38} skill {rp[0]:+6.1%}   90% interval {rp[1]:+6.1%} to {rp[2]:+6.1%}"
          "  (not deciding)")
    two = ('agent, its own range', 'band nudged by the agent')
    verdict = (f"CONTINUE to 60 s on the 135 held-out tasks ({', '.join(n for n in two if n in go)} passed)" if any(n in go for n in two)
               else 'ABANDON (neither interval reaches +10%)' if all(res[n][2] < .10 for n in two)
               else 'UNCLEAR: 40 more tasks once (N=80)' if N < 80 else 'ABANDON (still unclear at 80 tasks)')
elif STAGE == 'nudge':
    verdict = ('PASS: the nudge is worth a cheap-model test' if ok else
               'ABANDON the side call (needs +10% or more over the band with the low end above 0, and the low end '
               'against the control above 0)')
elif go:
    verdict = f'CONTINUE to all {len(LONG)} tasks ({", ".join(go)} passed: +10% or more, low end above 0)'
elif FIXED or all(hi < .10 for _, _, hi in res.values()):
    verdict = 'ABANDON (' + ('neither passed: +10% or more with the low end above 0' if FIXED else 'neither interval reaches +10%') + ')'
else:
    verdict = 'UNCLEAR: rerun with N=80' if N < 80 else 'ABANDON (still unclear at 80 tasks)'
print(f'\nDecision (rule fixed before the run): {verdict}\n')

print('Not deciding. Rank correlation of the guessed time left with the real time left, per checkpoint, against the\n'
      'up-front guess (prompt only, 2026-12-05) on the same tasks:')
for c in CKS:
    pc = [(x, a) for x, cc, a, _ in P if cc == c]
    if len(pc) >= 5:
        real = [x['d'] - c for x, _ in pc]
        print(f"  {c:3} s, {len(pc):2} tasks: in flight {st.correlation([a[0] for _, a in pc], real, method='ranked'):+.2f}"
              f" | up front {st.correlation([up[x['key']][0] for x, _ in pc], real, method='ranked'):+.2f}")

print("\nNot deciding. greg-eta's display every 10 s from 60 s; the agent's latest answer counts down between\n"
      "checkpoints and shows nothing once its 75% time has passed. held = the high end covered the real end, over\n"
      "ticks with a number; false <1 min = tasks that showed 'ETA <1 min' with 2+ min left.")
ans = {(x['key'], c): a for x, c, a, _ in P}
mins = lambda s: max(1, math.floor(s / 60 + .5))  # eta.ts mins (JS Math.round)


def shown(m, x, t):
    if m is None:
        return band(x, t)
    c = max((c for c in CKS if c <= t and (x['key'], c) in ans), default=None)
    if c is None:
        return None
    if isinstance(m, tuple):  # stage 3, post hoc: the latest answer's nudge on the band at t, as a product would show it
        f, a = band(x, t), ans[(x['key'], c)]
        if not f:
            return None
        nudged(x, c, a, m[1])  # makes sure the fit without x exists
        bb, e = FITS[x['key'], m[1]]
        z, B = zr(x, c, a)[0], max(f[0] - t, 1)
        return t + B * math.exp(bb * z + q(e, LOW_P)), t + B * math.exp(bb * z + q(e, HIGH_P))
    lo, hi = m(x, c, ans[(x['key'], c)])
    return (max(lo, t), hi) if hi > t else None


LIVE = (('nudged, on the live band', ('live', None)), ('control, on the live band', ('live', 0.))) if STAGE in ('nudge', 'fork') else ()
for name, m in (('band 0.4.4', None),) + tuple((n.replace(' of the others', '')[:24], m) for n, m in METHODS) + LIVE:
    ticks = n = held = lied = 0
    widths = []
    for x in pick:
        lie = False
        for t in range(MIN_SHOW, math.ceil(x['d']), TICK):
            ticks += 1
            r = shown(m, x, t)
            if not r:
                continue
            n += 1
            held += r[1] >= x['d']
            widths.append((r[1] - r[0]) / 60)
            lie |= mins(r[1] - t) == 1 and x['d'] - t >= 120
        lied += lie
    print(f"  {name[:25]:25} held {held / n:4.0%} | no number {1 - n / ticks:4.0%} | {st.median(widths):4.1f} min wide"
          f" | false <1 min {lied / len(pick):4.0%}")
