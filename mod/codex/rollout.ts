// Past task durations and the running task from Codex rollout files (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl).
// Reads only task start/end events; prompt text and paths in the files are never kept.
import { closeSync, openSync, readdirSync, readSync, statSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'

const KEEP = 600  // same window as the Claude Code mod

// Only these lines matter; checking the text first skips JSON.parse on the large tool-output lines.
function* taskEvents(lines: Iterable<string>) {
  for (const l of lines) {
    if (!l.includes('"task_') && !l.includes('"turn_aborted"')) continue
    try {
      const p = JSON.parse(l)?.payload
      if (p?.type === 'task_started' || p?.type === 'task_complete' || p?.type === 'turn_aborted') yield p
    } catch { /* a half-written line */ }
  }
}

export function codexDurations(lines: Iterable<string>): { start: number; d: number }[] {
  const out: { start: number; d: number }[] = []
  let open: { start: number; skip: boolean } | null = null
  for (const p of taskEvents(lines)) {
    if (p.type === 'task_started') open = { start: p.started_at, skip: p.turn_attribution?.turn_trigger === 'guardian_review' }
    else if (p.type === 'task_complete' && open && !open.skip) {
      const d = p.duration_ms != null ? p.duration_ms / 1000 : p.completed_at - p.started_at
      if (d > 0) out.push({ start: open.start, d })
      open = null
    } else open = null
  }
  return out
}

// since: the state carried over from lines already read
export function runningSince(lines: Iterable<string>, since: number | null = null): number | null {
  for (const p of taskEvents(lines)) since = p.type === 'task_started' ? p.started_at ?? null : null
  return since
}

export type Tail = { path: string; offset: number; rest: Buffer; since: number | null }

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
  const since = runningSince(all.subarray(0, cut).toString('utf8').split('\n'), t.since)
  return { path: t.path, offset: t.offset + n, rest: all.subarray(cut), since }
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
export async function loadCodexHistory(home: string): Promise<number[]> {
  const tasks: { start: number; d: number }[] = []
  for (const f of rollouts(join(home, 'sessions'))) {
    try { tasks.push(...codexDurations((await readFile(f, 'utf8')).split('\n'))) }
    catch { /* unreadable, over 512 MB, or archived mid-scan: skip that file only */ }
  }
  return tasks.sort((a, b) => b.start - a.start).slice(0, KEEP).map(t => t.d)
}

export function rolloutFor(home: string, threadId: string): string | null {
  // date folders and the ISO time in the name sort lexically, so the last match is the newest
  return rollouts(join(home, 'sessions')).filter(f => f.endsWith(`-${threadId}.jsonl`)).sort().pop() ?? null
}
