// Past task durations and the running task from Codex rollout files (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl).
// Reads only task start/end events; prompt text and paths in the files are never kept.
import { readdirSync, readFileSync } from 'node:fs'
import { basename, join } from 'node:path'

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

export function runningSince(lines: string[]): number | null {
  let since: number | null = null
  for (const p of taskEvents(lines)) since = p.type === 'task_started' ? p.started_at ?? null : null
  return since
}

function rollouts(home: string): string[] {
  const dir = join(home, 'sessions')
  return (readdirSync(dir, { recursive: true }) as string[])
    .filter(f => basename(f).startsWith('rollout-') && f.endsWith('.jsonl')).map(f => join(dir, f))
}

export function loadCodexHistory(home: string): number[] {
  try {
    const tasks = rollouts(home).flatMap(f => codexDurations(readFileSync(f, 'utf8').split('\n')))
    return tasks.sort((a, b) => b.start - a.start).slice(0, KEEP).map(t => t.d)
  } catch { return [] }
}

export function rolloutFor(home: string, threadId: string): string | null {
  try {
    // date folders and the ISO time in the name sort lexically, so the last match is the newest
    return rollouts(home).filter(f => f.endsWith(`-${threadId}.jsonl`)).sort().pop() ?? null
  } catch { return null }
}
