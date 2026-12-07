import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DatabaseSync } from 'node:sqlite'
import { HISTORY_SQL, loadOpencodeHistory, opencodeDurations } from './history.ts'

const msg = (sid: string, role: string, created: number, completed?: number, error?: unknown, variant?: string) =>
  ({ session_id: sid, data: JSON.stringify({ role, time: { created, completed }, error, model: { providerID: 'p', modelID: 'm', variant } }) })
const durs = (rows: { session_id: string; data: string }[]) => opencodeDurations(rows).map(t => t.d)

test('one task: user prompt to the reply finishing', () => {
  assert.deepEqual(durs([msg('a', 'user', 0), msg('a', 'assistant', 0, 90_000)]), [90])
})

test('a task ends at its last reply; newest task first', () => {
  const rows = [
    msg('a', 'user', 0), msg('a', 'assistant', 1, 30_000), msg('a', 'assistant', 30_001, 95_000),
    msg('a', 'user', 200_000), msg('a', 'assistant', 200_001, 260_000),
  ]
  assert.deepEqual(durs(rows), [60, 95])
})

test('aborted or unanswered tasks do not count', () => {
  const rows = [
    msg('a', 'user', 0), msg('a', 'assistant', 1, 40_000, { name: 'MessageAbortedError' }),
    msg('a', 'user', 100_000),
    msg('a', 'user', 200_000), msg('a', 'assistant', 200_001),
    msg('a', 'user', 300_000), msg('a', 'assistant', 300_001, 370_000),
  ]
  assert.deepEqual(durs(rows), [70])
})

test('interleaved sessions: each task ends inside its own session', () => {
  // HISTORY_SQL sorts by session first, so rows arrive grouped even when the times overlap
  const rows = [
    msg('a', 'user', 0), msg('a', 'assistant', 1, 100_000),
    msg('b', 'user', 10_000), msg('b', 'assistant', 10_001, 30_000),
  ]
  assert.deepEqual(durs(rows), [20, 100])
})

test('a bad row is skipped, the others still count', () => {
  const rows = [msg('a', 'user', 0), { session_id: 'a', data: '{bad' }, msg('a', 'assistant', 1, 80_000)]
  assert.deepEqual(durs(rows), [80])
})

test('a task keeps the effort variant of its prompt', () => {
  const rows = [
    msg('a', 'user', 0, undefined, undefined, 'max'), msg('a', 'assistant', 1, 90_000),
    msg('a', 'user', 100_000), msg('a', 'assistant', 100_001, 130_000),
  ]
  assert.deepEqual(opencodeDurations(rows).map(t => t.e ?? '-'), ['-', 'max'])
})

test('700 tasks keep the 600 newest', () => {
  const rows = []
  for (let i = 0; i < 700; i++) rows.push(msg('a', 'user', i * 1e6), msg('a', 'assistant', i * 1e6 + 1, i * 1e6 + (i + 2) * 1000))
  const d = durs(rows)
  assert.equal(d.length, 600)
  assert.equal(d[0], 701)
  assert.equal(d[599], 102)
})

test('db errors give an empty history', () => {
  assert.deepEqual(loadOpencodeHistory({ prepare() { throw new Error('locked') } }), [])
})

test('the query keeps top-level sessions only', () => {
  assert.match(HISTORY_SQL, /parent_id IS NULL/i)
})

test('a reload from the oldest kept task gives the same 600 tasks as a full read', () => {
  const db = new DatabaseSync(':memory:')
  db.exec('CREATE TABLE session (id TEXT, parent_id TEXT); CREATE TABLE message (id TEXT, session_id TEXT, time_created INTEGER, data TEXT)')
  db.exec("INSERT INTO session VALUES ('a', NULL), ('b', NULL), ('sub', 'a')")
  const add = db.prepare('INSERT INTO message VALUES (?, ?, ?, ?)')
  let id = 0
  const put = (r: { session_id: string; data: string }) => add.run(String(id++), r.session_id, JSON.parse(r.data).time.created, r.data)
  // 700 tasks over two sessions that overlap in time, plus a subagent's, so the cut lands mid-session
  for (let i = 0; i < 700; i++) {
    const s = i % 3 ? 'a' : 'b', t = i * 1e6
    for (const r of [msg(s, 'user', t), msg(s, 'assistant', t + 1, t + 2e5), msg(s, 'assistant', t + 2e5, t + (i + 300) * 1000)]) put(r)
    put(msg('sub', 'user', t + 5))
  }
  const full = loadOpencodeHistory(db)
  assert.equal(full.length, 600)
  assert.deepEqual(loadOpencodeHistory(db, full[599].start), full)
  // a task that ended later pushes the oldest out; the reload still reads none of the older ones
  for (const r of [msg('a', 'user', 7e8), msg('a', 'assistant', 7e8 + 1, 7e8 + 50_000)]) put(r)
  assert.deepEqual(loadOpencodeHistory(db, full[599].start), loadOpencodeHistory(db))
})
