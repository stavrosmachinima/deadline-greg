// Pure parts: transcript lines -> task durations, and (elapsed, history, last shown) -> status text.
// Port of greg/src/greg/transcripts.py `_file_turns` plus the filters of experiments/first_minute.py.

export const MIN_SHOW_S = 60   // 73% of tasks end inside the first minute: show nothing before it
export const MIN_HISTORY = 20  // fewer tasks still running at this elapsed time -> no range, just elapsed
export const LOW_P = 0.5       // low end: the typical case
export const HIGH_P: Record<string, number> = { cautious: 0.8, balanced: 0.75, bold: 0.7 }  // high end, by the optimism setting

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

/** Durations (s) of the finished, uninterrupted, unasked tasks in one transcript, gaps under 10 min. */
export function taskDurations(lines: Iterable<string>): number[] {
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
    if (!c.events.length || c.interrupted || c.asked) continue
    const ev = [c.start, ...c.events].sort((a, b) => a - b)
    let gap = 0
    for (let i = 1; i < ev.length; i++) gap = Math.max(gap, ev[i]! - ev[i - 1]!)
    const dur = c.ms ? c.ms / 1000 : ev[ev.length - 1]! - c.start
    if (dur > 1 && gap < 600) out.push(Math.round(dur * 10) / 10)
  }
  return out
}

/** Same rank rule as experiments/first_minute.py `q`. */
export function quantile(xs: number[], p: number): number {
  const s = [...xs].sort((a, b) => a - b)
  return s[Math.min(s.length - 1, Math.max(0, Math.ceil(p * (s.length + 1)) - 1))]!
}

/** Done-by bounds (total active seconds) for a task still running at `elapsed`, or null if history is too thin. */
export function bounds(elapsed: number, history: number[], hiP = 0.75): { lo: number; hi: number } | null {
  const still = history.filter(d => d > elapsed)
  if (still.length < MIN_HISTORY) return null
  return { lo: quantile(still, LOW_P), hi: quantile(still, hiP) }
}

const mins = (s: number) => Math.max(1, Math.round(s / 60))
export const CLOCK_S = 600  // remaining hi at or above this also shows a done-by clock time, for tasks you walk away from

/** "~HH:MM" for now + s, rounded up to 5 min: a clock range would read as precision the band doesn't have. */
const doneBy = (now: number, s: number) => {
  const d = new Date(Math.ceil((now + s * 1000) / 300_000) * 300_000)
  return `~${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

/**
 * Status text and the bounds to remember. `shown` is what was shown before: bounds only ever tighten, so the
 * range counts down instead of climbing as the task runs long (long-tailed durations push fresh bounds up).
 */
export function status(elapsed: number, history: number[], shown: { lo: number; hi: number } | null, hiP = 0.75, now = Date.now()) {
  if (elapsed < MIN_SHOW_S) return { text: undefined, shown }
  const fresh = bounds(elapsed, history, hiP)
  const b = shown && fresh ? { lo: Math.min(shown.lo, fresh.lo), hi: Math.min(shown.hi, fresh.hi) } : shown ?? fresh
  if (!b) return { text: `running · ${mins(elapsed)}m`, shown: b }
  if (elapsed >= b.hi) return { text: `running long · ${mins(elapsed)}m`, shown: b }
  const hi = b.hi - elapsed, lo = b.lo - elapsed
  if (hi < 60) return { text: 'ETA <1 min', shown: b }
  const text = lo < 60 || mins(lo) >= mins(hi) ? `ETA <${mins(hi)} min` : `ETA ${mins(lo)}-${mins(hi)} min`
  // ponytail: active-time band on a wall clock; a pause (question, permission prompt) pushes the real finish later
  return { text: hi >= CLOCK_S ? `${text} · ${doneBy(now, hi)}` : text, shown: b }
}
