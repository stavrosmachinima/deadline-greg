import json,glob,re,os
d=json.load(open(glob.glob(os.path.expanduser('~/.claude/plugins/store/greg-eta_greg-*.json'))[0]))
# tasks that showed a range: shown also logs '' and 'likely 1+ min', which hr skips but the Counter below would count
rs=[v for k,v in d.items() if k.startswith('task:') and v.get('model') and any(t.startswith('ETA') for _,t in v.get('shown') or [])]
def hr(rs):
  on=held=0;n=0
  for r in rs:
    b=on; sh=r['shown']
    for i,(s,t) in enumerate(sh):
      m=re.match(r'^ETA (?:<|\d+-)(\d+) min',t); e=sh[i+1][0] if i+1<len(sh) else r['active']
      if not m or e<=s: continue
      on+=e-s; held+=max(0,e-max(s,r['active']-int(m.group(1))*60))
    n+=on>b
  return f'{n:3} tasks {on/60:5.0f} min held {held/on if on else 0:4.0%}'
groups={
 'all':lambda r:True,
 'clean (answer, not asked, paused<60s)':lambda r:r['reason']=='answer' and not r['asked'] and r['paused']<60,
 'not clean':lambda r:not(r['reason']=='answer' and not r['asked'] and r['paused']<60),
 'ends <= 6.5 min':lambda r:r['active']<=390,
 'ends > 6.5 min':lambda r:r['active']>390,
 'with todos':lambda r:bool(r['todos']),
 'no todos':lambda r:not r['todos'],
}
for k,f in groups.items(): print(f'{k:40}',hr([r for r in rs if f(r)]))
import collections; print(collections.Counter(r['reason'] for r in rs), 'asked',sum(r['asked'] for r in rs))
H=[x for v in d['hist'].values() for x in v['d']]
L=[r['active'] for r in d.values() if isinstance(r,dict) and r.get('model') and 'active' in r]
for name,xs in (('history (mod loads)',H),('live records 0.2.5+',L)):
  o=[x for x in xs if x>60]
  print(f'{name:22} n={len(xs)} over60={len(o)} ({len(o)/len(xs):.0%}) of those >390s: {sum(x>390 for x in o)/len(o):.0%}  >600s: {sum(x>600 for x in o)/len(o):.0%}')
# calibration by elapsed minute in live: tasks still running at t, share whose end <= t + hi shown at t
import bisect
for t in (60,120,180,240,300,360):
  run=[r for r in rs if r['active']>t]; ok=tot=0
  for r in run:
    txt=[x for s,x in r['shown'] if s<=t]
    m=txt and re.match(r'^ETA (?:<|\d+-)(\d+) min',txt[-1])
    if m: tot+=1; ok+= r['active']-t <= int(m.group(1))*60
  print(f't={t}s running {len(run)} with number {tot} held {ok/tot if tot else 0:.0%}')
print('---- same sessions: live active vs history durations')
byS={}
for f,v in d['hist'].items(): byS[os.path.basename(f)[:-6]]=v['d']
both=lost=0
for r in sorted(rs,key=lambda r:-r['active']):
  if r['active']<=390: continue
  h=byS.get(r['session'])
  if h is None: print(f"active {r['active']:6.0f} session not in hist"); continue
  near=[x for x in h if abs(x-r['wall'])<30 or abs(x-r['active'])<30]
  print(f"active {r['active']:6.0f} wall {r['wall']:6.0f} paused {r['paused']:5.0f} asked {r['asked']!s:5} in hist: {'yes '+str(near[0]) if near else 'NO'}; hist max {max(h) if h else None}")
