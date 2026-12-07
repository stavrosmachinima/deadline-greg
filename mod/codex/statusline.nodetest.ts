import { test, after } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { status } from '../hooks/eta.ts'

const URI = 'ui://greg-eta/footer'
const NOW = Math.floor(Date.now() / 1000)
const ev = (payload: object) => JSON.stringify({ timestamp: '2026-12-02T00:00:00Z', type: 'event_msg', payload })
const ctx = (effort: string) => JSON.stringify({ timestamp: '2026-12-02T00:00:00Z', type: 'turn_context', payload: { effort } })

function fixture(): string {
  const home = mkdtempSync(join(tmpdir(), 'codex-home-'))
  const day = (d: string) => { const p = join(home, 'sessions', d); mkdirSync(p, { recursive: true }); return p }
  const hist: string[] = []
  for (let i = 0; i < 40; i++) {  // 40 finished tasks of 90, 100, ..., 480 s, at xhigh effort
    const s = 1_700_000_000 + i * 1000
    hist.push(ev({ type: 'task_started', started_at: s }), ctx('xhigh'), ev({ type: 'task_complete', started_at: s, completed_at: s + 90 + 10 * i, duration_ms: (90 + 10 * i) * 1000 }))
  }
  writeFileSync(join(day('2026/11/01'), 'rollout-2026-11-01T00-00-00-hist-0.jsonl'), hist.join('\n') + '\n')
  writeFileSync(join(day('2026/12/02'), 'rollout-2026-12-02T00-00-00-open-1.jsonl'), ev({ type: 'task_started', started_at: NOW - 100 }) + '\n')
  writeFileSync(join(day('2026/12/02'), 'rollout-2026-12-02T00-01-00-open-2.jsonl'), ev({ type: 'task_started', started_at: NOW - 165 }) + '\n')
  writeFileSync(join(day('2026/12/02'), 'rollout-2026-12-02T00-02-00-open-3.jsonl'), ev({ type: 'task_started', started_at: NOW - 20 }) + '\n')
  writeFileSync(join(day('2026/12/02'), 'rollout-2026-12-02T00-03-00-open-4.jsonl'), [ev({ type: 'task_started', started_at: NOW - 20 }), ctx('xhigh')].join('\n') + '\n')
  return home
}

function bigFixture(): string {  // ~35 MB of lines the loader must parse: several hundred ms if read in one go
  const home = mkdtempSync(join(tmpdir(), 'codex-big-'))
  const dir = join(home, 'sessions/2026/11/01')
  mkdirSync(dir, { recursive: true })
  const noise = Array(20_000).fill(ev({ type: 'task_noise', pad: 'x'.repeat(40) })).join('\n') + '\n'
  for (let i = 0; i < 16; i++) writeFileSync(join(dir, `rollout-2026-11-01T00-00-${String(i).padStart(2, '0')}-noise-${i}.jsonl`), noise)
  writeFileSync(join(dir, 'rollout-2026-11-01T01-00-00-open-1.jsonl'), ev({ type: 'task_started', started_at: NOW - 100 }) + '\n')
  return home
}

function emptyFixture(): string {  // a running thread, no finished task yet
  const home = mkdtempSync(join(tmpdir(), 'codex-empty-'))
  mkdirSync(join(home, 'sessions/2026/12/02'), { recursive: true })
  writeFileSync(join(home, 'sessions/2026/12/02/rollout-2026-12-02T00-00-00-open-1.jsonl'), ev({ type: 'task_started', started_at: NOW - 100 }) + '\n')
  return home
}

function server(home: string) {
  const p = spawn(process.execPath, [join(import.meta.dirname, 'statusline.ts')], { env: { ...process.env, CODEX_HOME: home } })
  const waiting = new Map<number, (r: any) => void>()
  const extra: any[] = []
  createInterface({ input: p.stdout }).on('line', l => {
    const m = JSON.parse(l)
    waiting.has(m.id) ? (waiting.get(m.id)!(m), waiting.delete(m.id)) : extra.push(m)
  })
  let id = 0
  const call = (method: string, params: object = {}) => new Promise<any>((resolve, reject) => {
    const n = ++id, t0 = Date.now()
    const timer = setTimeout(() => reject(new Error(`${method}: no reply in 500 ms`)), 500)
    waiting.set(n, m => { clearTimeout(timer); resolve({ ...m, ms: Date.now() - t0 }) })
    p.stdin.write(JSON.stringify({ jsonrpc: '2.0', id: n, method, params }) + '\n')
  })
  const read = async (threadId: string, state: string) => {
    const r = await call('resources/read', { uri: URI, _meta: { 'com.openai/codex-statusline-state': { thread: { id: threadId, agent: { state } } } } })
    assert.equal(r.result.contents.length, 1)
    assert.equal(r.result.contents[0].mimeType, 'application/json')
    return JSON.parse(r.result.contents[0].text)
  }
  return { p, call, read, extra }
}

const homes = [fixture(), emptyFixture(), bigFixture(), fixture()]
const [main, empty, big, gone] = homes.map(server)
after(() => {  // /tmp is often RAM: the big fixture alone is ~35 MB
  for (const s of [main, empty, big, gone]) s.p.kill()
  for (const h of homes) rmSync(h, { recursive: true, force: true })
})

test('a big history never delays a reply (Codex drops a slow status line for good)', async () => {
  await big.call('initialize', { protocolVersion: '2025-06-18' })
  for (let i = 0; i < 5; i++) {
    const r = await big.call('resources/read', { uri: URI, _meta: { 'com.openai/codex-statusline-state': { thread: { id: 'open-1', agent: { state: 'working' } } } } })
    assert.ok(r.ms < 150, `read ${i} took ${r.ms} ms`)
    await new Promise(ok => setTimeout(ok, 50))
  }
})

const hist = Array.from({ length: 40 }, (_, i) => 90 + 10 * i)
const want = (elapsed: number) => `⏳ ${status(elapsed, hist).text}`

test('initialize offers tools and resources', async () => {
  const r = await main.call('initialize', { protocolVersion: '2025-06-18' })
  assert.ok(r.result.capabilities.tools && r.result.capabilities.resources)
})

test('tools/list: one status line tool', async () => {
  const { result } = await main.call('tools/list')
  assert.equal(result.tools.length, 1)
  assert.deepEqual(result.tools[0]._meta['openai/ui'].entrypoints[0], { type: 'statusline', resourceUri: URI })
})

test('a working thread shows its ETA; each thread has its own elapsed', async () => {
  const one = await main.read('open-1', 'working'), two = await main.read('open-2', 'thinking')
  assert.equal(one.children[0], want(100))
  assert.equal(two.children[0], want(165))
  assert.notEqual(one.children[0], two.children[0])
})

test('first minute: a bare hourglass, so the provider is seen working before any range', async () => {
  assert.equal((await main.read('open-3', 'working')).children[0], '⏳')
})

test('first minute at an effort where most past tasks ran long: likely 1+ min', async () => {
  assert.equal((await main.read('open-4', 'working')).children[0], '⏳ likely 1+ min')
})

test('nothing when the thread is not running or not found', async () => {
  assert.equal(await main.read('open-1', 'ready'), null)
  assert.equal(await main.read('no-such-thread', 'working'), null)
})

test('a running thread with no history yet: its running time, never NaN', async () => {
  assert.equal((await empty.read('open-1', 'working')).children[0], `⏳ ${status(100, []).text}`)
})

test('a reload that finds no history keeps the old one', async () => {
  const pause = (ms: number) => new Promise(ok => setTimeout(ok, ms))
  await pause(200)  // the first load
  assert.equal((await gone.read('open-1', 'working')).children[0], want(100))
  rmSync(join(homes[3], 'sessions/2026/11/01'), { recursive: true })  // e.g. archived, or briefly unreadable
  assert.equal(await gone.read('open-1', 'ready'), null)  // a task ended: reload
  await pause(200)
  assert.equal((await gone.read('open-1', 'working')).children[0], want(100))
})

test('a notification gets no reply', async () => {
  const before = main.extra.length
  main.p.stdin.write(JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) + '\n')
  await main.call('ping')
  assert.equal(main.extra.length, before)
})
