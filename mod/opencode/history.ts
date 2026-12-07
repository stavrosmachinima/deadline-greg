// Past task durations from opencode's sqlite db: a task runs from a user message to its last reply finishing.
// Reads only role, times, the error flag and the effort variant; prompt text and paths in the rows are never kept.
import type { Past } from '../hooks/eta.ts'

export const HISTORY_SQL = `SELECT m.session_id, m.data FROM message m JOIN session s ON s.id = m.session_id
WHERE s.parent_id IS NULL AND m.time_created >= ? ORDER BY m.session_id, m.time_created, m.id`

const KEEP = 600  // same window as the Claude Code mod

export function opencodeDurations(rows: { session_id: string; data: string }[]): (Past & { start: number })[] {
  const tasks: (Past & { start: number })[] = []
  let sid = '', start: number | null = null, end: number | null = null, failed = false, e: string | null = null
  const flush = () => {
    const dur = start !== null && end !== null && !failed ? (end - start) / 1000 : 0
    if (dur > 1) tasks.push({ start: start!, d: Math.round(dur * 10) / 10, e })
    start = end = null; failed = false
  }
  for (const r of rows) {
    let m: any
    try { m = JSON.parse(r.data) } catch { continue }
    if (r.session_id !== sid) { flush(); sid = r.session_id }
    if (m?.role === 'user') { flush(); start = m.time?.created ?? null; e = m.model?.variant ?? null }
    else if (m?.role === 'assistant' && start !== null) { end = m.time?.completed ?? null; failed = !!m.error }
  }
  flush()
  return tasks.sort((a, b) => b.start - a.start).slice(0, KEEP)
}

// since: read only messages from then on (ms); 0 reads the whole table
export function loadOpencodeHistory(db: { prepare(sql: string): { all(...params: number[]): any[] } }, since = 0) {
  try { return opencodeDurations(db.prepare(HISTORY_SQL).all(since)) } catch { return [] }
}
