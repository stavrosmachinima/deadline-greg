import { status, hitRate } from '../../mod/hooks/eta.ts'
import { readFileSync, readdirSync } from 'fs'
const dir = process.env.HOME + '/.claude/plugins/store/'
const d = JSON.parse(readFileSync(dir + readdirSync(dir).find(f => f.startsWith('greg-eta_greg-'))!, 'utf8'))
const live = JSON.parse(readFileSync('live_ms.json', 'utf8')) as any[]
const hist = Object.entries(d.hist) as [string, any][]
// band-only replay (no steps) of each live task against the mod's history minus its own session; end = `key`
function run(key: 'active' | 'ms') {
  const recs = live.filter(r => r[key] > 60).map(r => {
    const h = hist.filter(([f]) => !f.includes(r.session)).flatMap(([, v]) => v.d)
    const shown: [number, string][] = []
    for (let t = 60; t < r[key]; t += 10) { const s = status(t, h).text; if (s) shown.push([t, s]) }
    return { active: r[key], shown }
  })
  return hitRate(recs)
}
console.log('clock incl. permission waits (as now):', run('active'))
console.log('clock excl. permission waits         :', run('ms'))
