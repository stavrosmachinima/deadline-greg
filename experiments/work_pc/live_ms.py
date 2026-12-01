"""greg-eta's own records (v1 clock: permission waits counted as work) with each task's summed turn_duration from
its transcript, written to live_ms.json for sim.ts / sim2.ts. Session ids and numbers only, no prompt text.
Run from this folder: python3 live_ms.py && node --experimental-strip-types sim2.ts"""
import glob, json, os
from datetime import datetime

d = json.load(open(glob.glob(os.path.expanduser('~/.claude/plugins/store/greg-eta_greg-*.json'))[0]))
ts = lambda x: datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp()
out = []
for r in [v for v in d.values() if isinstance(v, dict) and v.get('model') and v.get('active', 0) > 60]:
    f = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{r['session']}.jsonl"))
    if not f:
        continue
    t0, ms = r['at'] / 1000, 0
    for line in open(f[0], errors='ignore'):
        try:
            x = json.loads(line)
            t = ts(x['timestamp'])
        except Exception:
            continue
        if t0 - 3 <= t <= t0 + r['wall'] + 3 and x.get('type') == 'system' and x.get('subtype') == 'turn_duration':
            ms += x.get('durationMs', 0)
    out.append(dict(session=r['session'], active=r['active'], ms=ms / 1000, asked=r['asked']))
json.dump(out, open('live_ms.json', 'w'))
print(len(out), 'tasks')
