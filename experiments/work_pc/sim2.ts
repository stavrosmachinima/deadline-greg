import { status, hitRate } from '../../mod/hooks/eta.ts'
import { td2 } from './td2.ts'
import { readFileSync, readdirSync } from 'fs'
const dir = process.env.HOME + '/.claude/plugins/store/'
const d = JSON.parse(readFileSync(dir + readdirSync(dir).find(f => f.startsWith('greg-eta_greg-'))!, 'utf8'))
const live = JSON.parse(readFileSync('live_ms.json', 'utf8')) as any[]
const files = Object.keys(d.hist)
const H = (keep: boolean) => files.map(f => [f, td2(readFileSync(f, 'utf8').split('\n'), keep)] as [string, number[]])
for (const keep of [false, true]) {
  const hist = H(keep), all = hist.flatMap(([, v]) => v), o = all.filter(x => x > 60)
  const recs = live.filter(r => r.ms > 60).map(r => {
    const h = hist.filter(([f]) => !f.includes(r.session)).flatMap(([, v]) => v)
    const shown: [number, string][] = []
    for (let t = 60; t < r.ms; t += 10) { const s = status(t, h).text; if (s) shown.push([t, s]) }
    return { active: r.ms, shown }
  })
  console.log(keep ? 'history keeps waited/asked tasks:' : 'history as now:                 ', `${all.length} tasks, >390s ${(o.filter(x => x > 390).length / o.length * 100).toFixed(0)}% of >60s |`, JSON.stringify(hitRate(recs)))
}
