// Pure parts: transcript lines -> task durations, and (elapsed, history) -> status text.
// Port of greg/src/greg/transcripts.py `_file_turns` plus the filters of experiments/first_minute.py.


type Cur = { start: number; events: number[]; ms: number; interrupted: boolean; asked: boolean }

const SKIP_PREFIX = ['<local-command', '<system-reminder', '<task-notification']

function promptText(d: any, content: unknown): string | null {
  if (d.type !== 'user' || d.isMeta || d.isSidechain || d.isCompactSummary) return null
  let c: unknown = content
  if (Array.isArray(c)) {
    if (c.some(b => b && b.type === 'tool_result')) return null
    c = c.filter(b => b && b.type === 'text' && typeof b.text === 'string').map(b => b.text).join(' ')
  }
  if (typeof c !== 'string' || !c.trim()) return null
  if (SKIP_PREFIX.some(p => (c as string).startsWith(p))) return null
  return c
}

export function td2(lines: Iterable<string>, keepWaited: boolean): number[] {
  const tasks: Cur[] = []
  let cur: Cur | null = null
  for (const line of lines) {
    let d: any, t: number, content: unknown, p: string | null
    try {
      d = JSON.parse(line)
      t = Date.parse(d.timestamp) / 1000
      if (!Number.isFinite(t)) continue
      content = d.message && typeof d.message === 'object' ? d.message.content : undefined
      p = promptText(d, content)
    } catch { continue }
    if (p !== null && !p.includes('[Request interrupted by user')) {
      if (cur) tasks.push(cur)
      cur = { start: t, events: [], ms: 0, interrupted: false, asked: false }
      continue
    }
    if (!cur) continue
    if (p !== null) cur.interrupted = true
    if (d.type === 'system' && d.subtype === 'turn_duration' && typeof d.durationMs === 'number') cur.ms += d.durationMs
    if ((d.type === 'user' || d.type === 'assistant') && !d.isSidechain) {
      cur.events.push(t)
      if (d.type === 'assistant' && Array.isArray(content))
        for (const b of content) if (b && b.type === 'tool_use' && b.name === 'AskUserQuestion') cur.asked = true
    }
  }
  if (cur) tasks.push(cur)
  const out: number[] = []
  for (const c of tasks) {
    if (!c.events.length || c.interrupted || (c.asked && !(keepWaited && c.ms))) continue
    const ev = [c.start, ...c.events].sort((a, b) => a - b)
    let gap = 0
    for (let i = 1; i < ev.length; i++) gap = Math.max(gap, ev[i]! - ev[i - 1]!)
    const dur = c.ms ? c.ms / 1000 : ev[ev.length - 1]! - c.start
    if (dur > 1 && (gap < 600 || (keepWaited && c.ms))) out.push(Math.round(dur * 10) / 10)
  }
  return out
}
