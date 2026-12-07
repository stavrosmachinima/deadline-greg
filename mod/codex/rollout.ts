// Past task durations and the running task from Codex rollout files (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl).
// Reads only task start/end events, effort and the session's source; prompt text and paths in the files are never kept.
import { closeSync, fstatSync, openSync, readdirSync, readSync, statSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import type { Past } from '../hooks/eta.ts'

const KEEP = 600  // same window as the Claude Code mod

// Only these lines matter; checking the text first skips JSON.parse on the large tool-output lines.
function* taskEvents(lines: Iterable<string>) {
  for (const l of lines) {
    if (!l.includes('"task_') && !l.includes('"turn_aborted"') && !l.includes('"turn_context"') && !l.includes('"session_meta"')) continue
    try {
      const j = JSON.parse(l), p = j?.payload
      if (j?.type === 'turn_context') yield { type: 'turn_context', effort: p?.effort ?? null }  // written after task_started
      else if (j?.type === 'session_meta') yield { type: 'session_meta', subagent: !!p?.source?.subagent }
      else if (p?.type === 'task_started' || p?.type === 'task_complete' || p?.type === 'turn_aborted') yield p
    } catch { /* a half-written line */ }
  }
}

export function codexDurations(lines: Iterable<string>): (Past & { start: number })[] {
  const out: (Past & { start: number })[] = []
  let open: { start: number; skip: boolean; e: string | null } | null = null
  for (const p of taskEvents(lines)) {
    if (p.type === 'session_meta') { if (p.subagent) return [] }  // a subagent's thread (guardian checks): not the user's tasks
    else if (p.type === 'turn_context') { if (open) open.e = p.effort }
    else if (p.type === 'task_started') open = { start: p.started_at, skip: p.turn_attribution?.turn_trigger === 'guardian_review', e: null }
    else if (p.type === 'task_complete' && open && !open.skip) {
      const d = p.duration_ms != null ? p.duration_ms / 1000 : p.completed_at - p.started_at
      if (d > 0) out.push({ start: open.start, d, e: open.e })
      open = null
    } else open = null
  }
  return out
}

// The open task's start and effort; r: the state carried over from lines already read
export function running(lines: Iterable<string>, r: { since: number | null; effort?: string | null } = { since: null }) {
  let { since, effort } = r
  for (const p of taskEvents(lines)) {
    if (p.type === 'turn_context') effort = p.effort
    else if (p.type !== 'session_meta') { since = p.type === 'task_started' ? p.started_at ?? null : null; effort = null }
  }
  return { since, effort }
}

export type Tail = { path: string; offset: number; rest: Buffer; since: number | null; effort?: string | null }

// Reads only the bytes appended since the last call. A line without its newline yet waits in rest, as bytes,
// so a character cut in two by the writer is decoded once whole.
export function follow(t: Tail): Tail {
  const size = statSync(t.path).size
  if (size < t.offset) t = { path: t.path, offset: 0, rest: Buffer.alloc(0), since: null }  // file rewritten
  if (size === t.offset) return t
  const buf = Buffer.alloc(size - t.offset)
  const fd = openSync(t.path, 'r')
  let n: number
  try { n = readSync(fd, buf, 0, buf.length, t.offset) } finally { closeSync(fd) }
  const all = Buffer.concat([t.rest, buf.subarray(0, n)])
  const cut = all.lastIndexOf(0x0a) + 1
  // rest is copied: a view into all would keep the whole chunk read (the newest task, on a first read) alive
  return { path: t.path, offset: t.offset + n, rest: Buffer.from(all.subarray(cut)), ...running(all.subarray(0, cut).toString('utf8').split('\n'), t) }
}

// With their quotes: a tool output that quotes an event holds \"task_started\", whose escaped quotes never match.
const MARKS = ['task_started', 'task_complete', 'turn_aborted'].map(t => Buffer.from(`"type":"${t}"`))

// Where a thread's first read starts: just before its newest task event, found reading backwards, so a long thread
// costs its newest task, not its whole history (a full read is ~2.3 ms/MB, on the status line's reply path).
export function lastTaskAt(path: string, step = 1 << 20): number {
  const fd = openSync(path, 'r')
  try {
    const size = fstatSync(fd).size, buf = Buffer.alloc(step + 64)
    for (let end = size; end > 0; end -= step) {
      const from = Math.max(0, end - step)
      const n = readSync(fd, buf, 0, Math.min(end + 64, size) - from, from)  // 64 bytes past end: a mark cut at the edge still matches
      const hit = Math.max(...MARKS.map(m => buf.subarray(0, n).lastIndexOf(m)))
      // the event's type sits ~100 bytes into its line; the cut line 4 KB back fails JSON.parse and is skipped
      if (hit >= 0) return Math.max(0, from + hit - 4096)
    }
    return 0
  } finally { closeSync(fd) }
}

// A folder it cannot read (say, left root-owned by `sudo codex`) is skipped, not the whole history.
function rollouts(dir: string, out: string[] = []): string[] {
  let entries
  try { entries = readdirSync(dir, { withFileTypes: true }) } catch { return out }
  for (const e of entries) {
    const p = join(dir, e.name)
    if (e.isDirectory()) rollouts(p, out)
    else if (e.name.startsWith('rollout-') && e.name.endsWith('.jsonl')) out.push(p)
  }
  return out
}

// Async, one file at a time: the status line keeps answering between files (a full load is ~1 s on 258 MB).
export async function loadCodexHistory(home: string): Promise<Past[]> {
  const tasks: (Past & { start: number })[] = []
  for (const f of rollouts(join(home, 'sessions'))) {
    try { tasks.push(...codexDurations((await readFile(f, 'utf8')).split('\n'))) }
    catch { /* unreadable, over 512 MB, or archived mid-scan: skip that file only */ }
  }
  return tasks.sort((a, b) => b.start - a.start).slice(0, KEEP)
}

export function rolloutFor(home: string, threadId: string): string | null {
  // date folders and the ISO time in the name sort lexically, so the last match is the newest
  return rollouts(join(home, 'sessions')).filter(f => f.endsWith(`-${threadId}.jsonl`)).sort().pop() ?? null
}
