import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { codexDurations, loadCodexHistory, rolloutFor, runningSince } from './rollout.ts'

const ev = (payload: object) => JSON.stringify({ timestamp: '2026-12-02T16:41:31.323Z', type: 'event_msg', payload })
const started = (at: number, trigger?: string) =>
  ev({ type: 'task_started', started_at: at, ...(trigger ? { turn_attribution: { turn_trigger: trigger } } : {}) })
const done = (started_at: number, completed_at: number, duration_ms?: number) =>
  ev({ type: 'task_complete', started_at, completed_at, duration_ms })
const aborted = ev({ type: 'turn_aborted', reason: 'interrupted' })
const busy = [ev({ type: 'token_count' }), ev({ type: 'exec_command_end' }), ev({ type: 'agent_message' })]

test('a task lasts duration_ms, or completed_at minus started_at without it', () => {
  assert.deepEqual(codexDurations([started(1000), done(1000, 1107, 106621)]), [{ start: 1000, d: 106.621 }])
  assert.deepEqual(codexDurations([started(1000), done(1000, 1090)]), [{ start: 1000, d: 90 }])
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
  assert.deepEqual(codexDurations([started(0), aborted, started(100), done(100, 190, 90_000)]), [{ start: 100, d: 90 }])
})

test('a truncated last line is skipped, earlier tasks still count', () => {
  const lines = [started(0), done(0, 90, 90_000), started(100), done(100, 150, 50_000).slice(0, 40)]
  assert.deepEqual(codexDurations(lines), [{ start: 0, d: 90 }])
})

test('runningSince: the open task_started, closed by task_complete or turn_aborted', () => {
  assert.equal(runningSince([started(1000), ...busy]), 1000)
  assert.equal(runningSince([started(1000), ...busy, done(1000, 1090)]), null)
  assert.equal(runningSince([started(1000), done(1000, 1090), started(2000), ...busy]), 2000)
  assert.equal(runningSince([started(1000), ...busy, aborted]), null)
})

test('rolloutFor finds the thread in an older date folder', () => {
  const home = mkdtempSync(join(tmpdir(), 'codex-home-'))
  for (const [day, id] of [['2026/11/30', 'abc-123'], ['2026/12/01', 'zzz-999'], ['2026/12/02', 'yyy-888']]) {
    mkdirSync(join(home, 'sessions', day), { recursive: true })
    writeFileSync(join(home, 'sessions', day, `rollout-${day.replaceAll('/', '-')}T10-00-00-${id}.jsonl`), '')
  }
  assert.equal(rolloutFor(home, 'abc-123'), join(home, 'sessions/2026/11/30/rollout-2026-11-30T10-00-00-abc-123.jsonl'))
  assert.equal(rolloutFor(home, 'nope'), null)
})

test('loadCodexHistory: newest tasks across files; empty home gives []', () => {
  const home = mkdtempSync(join(tmpdir(), 'codex-home-'))
  assert.deepEqual(loadCodexHistory(home), [])
  mkdirSync(join(home, 'sessions/2026/12/01'), { recursive: true })
  writeFileSync(join(home, 'sessions/2026/12/01/rollout-a.jsonl'), [started(100), done(100, 200, 100_000)].join('\n'))
  writeFileSync(join(home, 'sessions/2026/12/01/rollout-b.jsonl'), [started(500), done(500, 530, 30_000)].join('\n'))
  assert.deepEqual(loadCodexHistory(home), [30, 100])
})
