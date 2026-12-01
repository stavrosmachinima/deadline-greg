import json,glob,os,collections as C
from datetime import datetime
d=json.load(open(glob.glob(os.path.expanduser('~/.claude/plugins/store/greg-eta_greg-*.json'))[0]))
rs=[v for v in d.values() if isinstance(v,dict) and v.get('model') and v.get('active',0)>60]
ts=lambda x: datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
for r in sorted(rs,key=lambda r:-r['active']):
  f=glob.glob(os.path.expanduser(f"~/.claude/projects/*/{r['session']}.jsonl"))
  if not f: continue
  t0=r['at']/1000; ms=0; start={}; dur=C.Counter()
  for line in open(f[0],errors='ignore'):
    try: x=json.loads(line); t=ts(x['timestamp'])
    except Exception: continue
    if t<t0-3 or t>t0+r['wall']+3: continue
    if x.get('type')=='system' and x.get('subtype')=='turn_duration': ms+=x.get('durationMs',0)
    if x.get('isSidechain'): continue
    c=x['message'].get('content') if isinstance(x.get('message'),dict) else None
    if not isinstance(c,list): continue
    for b in c:
      if not isinstance(b,dict): continue
      if b.get('type')=='tool_use': start[b['id']]=(t,b['name'])
      if b.get('type')=='tool_result' and b.get('tool_use_id') in start:
        s,nm=start.pop(b['tool_use_id']); dur[nm]+=t-s
  if not ms: continue
  low=ms/1000/r['active']<.8
  top=', '.join(f'{k} {v:.0f}' for k,v in dur.most_common(3))
  print(f"{'LOW' if low else 'ok '} active {r['active']:5.0f} turn {ms/1000:5.0f} gap {r['active']-ms/1000:5.0f} tools {sum(dur.values()):5.0f} | {top}")
