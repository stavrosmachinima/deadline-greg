import { test, after } from 'node:test'
import assert from 'node:assert/strict'
import { appendFileSync, chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { codexDurations, follow, lastTaskAt, loadCodexHistory, rolloutFor, running } from './rollout.ts'

const root = mkdtempSync(join(tmpdir(), 'codex-rollout-'))
after(() => rmSync(root, { recursive: true, force: true }))  // /tmp is often RAM

const ev = (payload: object) => JSON.stringify({ timestamp: '2026-12-02T16:41:31.323Z', type: 'event_msg', payload })
const started = (at: number, trigger?: string) =>
  ev({ type: 'task_started', started_at: at, ...(trigger ? { turn_attribution: { turn_trigger: trigger } } : {}) })
const done = (started_at: number, completed_at: number, duration_ms?: number) =>
  ev({ type: 'task_complete', started_at, completed_at, duration_ms })
const aborted = ev({ type: 'turn_aborted', reason: 'interrupted' })
const busy = [ev({ type: 'token_count' }), ev({ type: 'exec_command_end' }), ev({ type: 'agent_message' })]
const ctx = (effort: string) => JSON.stringify({ timestamp: '2026-12-02T16:41:31.323Z', type: 'turn_context', payload: { cwd: '/', effort } })
const meta = (source: unknown) => JSON.stringify({ timestamp: '2026-12-02T16:41:31.323Z', type: 'session_meta', payload: { id: 'x', source } })

test('a task lasts duration_ms, or completed_at minus started_at without it', () => {
  assert.deepEqual(codexDurations([started(1000), done(1000, 1107, 106621)]), [{ start: 1000, d: 106.621, e: null }])
  assert.deepEqual(codexDurations([started(1000), done(1000, 1090)]), [{ start: 1000, d: 90, e: null }])
})

test('guardian reviews are skipped; user, exec and unattributed turns count', () => {
  const lines = [
    started(0, 'guardian_review'), done(0, 50, 50_000),
    started(100, 'user'), done(100, 160, 60_000),
    started(200, 'exec'), done(200, 270, 70_000),
    started(300), done(300, 380, 80_000),
  ]
  assert.deepEqual(codexDurations(lines).map(t => t.d), [60, 70, 80])
})

test('an aborted turn has no duration', () => {
  assert.deepEqual(codexDurations([started(0), aborted, started(100), done(100, 190, 90_000)]), [{ start: 100, d: 90, e: null }])
})

test('a truncated last line is skipped, earlier tasks still count', () => {
  const lines = [started(0), done(0, 90, 90_000), started(100), done(100, 150, 50_000).slice(0, 40)]
  assert.deepEqual(codexDurations(lines), [{ start: 0, d: 90, e: null }])
})

test('a task keeps the effort of its turn_context', () => {
  const lines = [meta('cli'), started(0), ctx('xhigh'), done(0, 90, 90_000), started(100), done(100, 130, 30_000)]
  assert.deepEqual(codexDurations(lines).map(t => t.e ?? '-'), ['xhigh', '-'])
})

test('a subagent rollout is not the user\'s tasks: skipped', () => {
  const lines = [meta({ subagent: { other: 'guardian' } }), started(0), ctx('high'), done(0, 5, 5_000)]
  assert.deepEqual(codexDurations(lines), [])
})

test('running: the open task_started, closed by task_complete or turn_aborted, with its effort', () => {
  const since = (lines: string[]) => running(lines).since
  assert.equal(since([started(1000), ...busy]), 1000)
  assert.equal(since([started(1000), ...busy, done(1000, 1090)]), null)
  assert.equal(since([started(1000), done(1000, 1090), started(2000), ...busy]), 2000)
  assert.equal(since([started(1000), ...busy, aborted]), null)
  assert.deepEqual(running([started(1000), ctx('xhigh'), ...busy]), { since: 1000, effort: 'xhigh' })
  assert.deepEqual(running([started(1000), ctx('xhigh'), done(1000, 1090), started(2000)]), { since: 2000, effort: null })
})

test('rolloutFor finds the thread in an older date folder', () => {
  const home = mkdtempSync(join(root, 'codex-home-'))
  for (const [day, id] of [['2026/11/30', 'abc-123'], ['2026/12/01', 'zzz-999'], ['2026/12/02', 'yyy-888']]) {
    mkdirSync(join(home, 'sessions', day), { recursive: true })
    writeFileSync(join(home, 'sessions', day, `rollout-${day.replaceAll('/', '-')}T10-00-00-${id}.jsonl`), '')
  }
  assert.equal(rolloutFor(home, 'abc-123'), join(home, 'sessions/2026/11/30/rollout-2026-11-30T10-00-00-abc-123.jsonl'))
  assert.equal(rolloutFor(home, 'nope'), null)
})

test('follow reads only what was appended, across a line cut mid-character', () => {
  const f = join(mkdtempSync(join(root, 'codex-tail-')), 'rollout.jsonl')
  const end = Buffer.from(ev({ type: 'task_complete', started_at: 1000, completed_at: 1090, last_agent_message: 'έτοιμο' }) + '\n')
  const cut = end.indexOf(Buffer.from('έ')) + 1  // inside the two bytes of 'έ'
  writeFileSync(f, Buffer.concat([Buffer.from(started(1000) + '\n'), end.subarray(0, cut)]))
  let t = follow({ path: f, offset: 0, rest: Buffer.alloc(0), since: null })
  assert.equal(t.since, 1000)
  appendFileSync(f, end.subarray(cut))
  t = follow(t)
  assert.equal(t.since, null)
  appendFileSync(f, started(2000) + '\n' + ev({ type: 'token_count' }) + '\n')
  t = follow(t)
  assert.equal(t.since, 2000)
  appendFileSync(f, ctx('max') + '\n')
  assert.deepEqual([follow(t).since, follow(t).effort], [2000, 'max'])  // effort arrives after the start
})

test('follow starts over when the file was rewritten shorter', () => {
  const f = join(mkdtempSync(join(root, 'codex-tail-')), 'rollout.jsonl')
  writeFileSync(f, [started(1000), ctx('max'), ...busy].join('\n') + '\n')
  const t = follow({ path: f, offset: 0, rest: Buffer.alloc(0), since: null })
  assert.deepEqual([t.since, t.effort], [1000, 'max'])
  writeFileSync(f, started(2000) + '\n')
  assert.deepEqual([follow(t).since, follow(t).effort], [2000, null])
})

test('lastTaskAt: a first read from the newest task event matches a full read, at any step', () => {
  const f = join(mkdtempSync(join(root, 'codex-last-')), 'rollout.jsonl')
  // tool output that quotes a task event (escaped in the file) and has 2-byte characters to cut in half
  const out = ev({ type: 'exec_command_end', aggregated_output: 'é'.repeat(9000) + ' {"type":"task_started"} {"type":"task_complete"}' })
  const lines = [meta({}), started(1000), ctx('low'), out, done(1000, 1100, 100_000), out, started(2000), out, ctx('max'), out, aborted, out]
  const read = (offset: number) => { const t = follow({ path: f, offset, rest: Buffer.alloc(0), since: null }); return [t.since, t.effort, t.offset] }
  for (let n = 1; n <= lines.length; n++) {
    writeFileSync(f, lines.slice(0, n).join('\n') + '\n')
    for (const step of [17, 300, 4096, 1 << 20]) assert.deepEqual(read(lastTaskAt(f, step)), read(0), `${n} lines, step ${step}`)
    if (n === 10) assert.ok(lastTaskAt(f) > 30_000)  // of the ~36 KB before the newest start, only 4 KB is read
  }
})

test('loadCodexHistory: newest tasks across files; empty home gives []', async () => {
  const home = mkdtempSync(join(root, 'codex-home-'))
  assert.deepEqual(await loadCodexHistory(home), [])
  mkdirSync(join(home, 'sessions/2026/12/01'), { recursive: true })
  writeFileSync(join(home, 'sessions/2026/12/01/rollout-a.jsonl'), [started(100), done(100, 200, 100_000)].join('\n'))
  writeFileSync(join(home, 'sessions/2026/12/01/rollout-b.jsonl'), [started(500), done(500, 530, 30_000)].join('\n'))
  assert.deepEqual((await loadCodexHistory(home)).map(t => t.d), [30, 100])
})

// A root-owned file or date folder (left by a `sudo codex` run) used to wipe the whole history.
test('a file or folder it cannot read is skipped; the rest still counts', { skip: process.getuid?.() === 0 && 'root reads everything' }, async () => {
  const home = mkdtempSync(join(root, 'codex-home-'))
  const day = (d: string) => { const p = join(home, 'sessions', d); mkdirSync(p, { recursive: true }); return p }
  writeFileSync(join(day('2026/12/01'), 'rollout-a-t1.jsonl'), [started(100), done(100, 200, 100_000)].join('\n'))
  writeFileSync(join(day('2026/12/01'), 'rollout-b-t2.jsonl'), [started(500), done(500, 530, 30_000)].join('\n'))
  const file = join(day('2026/12/01'), 'rollout-c-t3.jsonl'), dir = day('2026/12/02')
  writeFileSync(file, [started(900), done(900, 990, 90_000)].join('\n'))
  writeFileSync(join(dir, 'rollout-d-t4.jsonl'), [started(1900), done(1900, 1990, 90_000)].join('\n'))
  chmodSync(file, 0o000); chmodSync(dir, 0o000)
  try {
    assert.deepEqual((await loadCodexHistory(home)).map(t => t.d), [30, 100])
    assert.equal(rolloutFor(home, 't1'), join(home, 'sessions/2026/12/01/rollout-a-t1.jsonl'))
  } finally { chmodSync(file, 0o644); chmodSync(dir, 0o755) }
})
