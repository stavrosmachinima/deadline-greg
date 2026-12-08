// Pure parts: transcript lines -> past tasks (duration, effort), and (elapsed, history) -> status text.
// Port of greg/src/greg/transcripts.py `_file_turns` plus the filters of experiments/first_minute.py.

export const MIN_SHOW_S = 60   // 73% of tasks end inside the first minute: no range before it
export const MIN_HISTORY = 20  // fewer tasks still running at this elapsed time -> no range, just elapsed
export const LOW_P = 0.5       // low end: the typical case
export const HIGH_P: Record<string, number> = { cautious: 0.8, balanced: 0.75, bold: 0.7 }  // high end, by the optimism setting
export const MIN_LEVEL = 20    // past tasks at an effort level before it can be called long

// Effort as Claude Code, opencode (variant) and Codex name it, in the groups of experiments/first_minute_level.py
const LEVEL = new Map([['minimal', 0], ['low', 0], ['medium', 0], ['high', 1], ['xhigh', 2], ['max', 2]])

export type Past = { d: number; e?: string | null }  // seconds; effort, null or absent when unknown

type Cur = { start: number; events: number[]; ms: number; interrupted: boolean; asked: boolean; e?: string | null }

const SKIP_PREFIX = ['<local-command', '<system-reminder', '<task-notification']
const EFFORT = /"output_config":\{[^{}]*?"effort":"(\w+)"/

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

/**
 * Durations (s) of the finished, uninterrupted tasks in one transcript. Claude Code's turn_duration leaves out
 * waits on the person (permission prompts, questions); a task without one is timed by wall clock and kept only if
 * unasked with gaps under 10 min, as such waits would count. Each keeps the effort of its first model request.
 */
export function taskDurations(lines: Iterable<string>): Past[] {
  const tasks: Cur[] = []
  let cur: Cur | null = null
  for (const line of lines) {
    if (line.slice(0, 120).includes('"type":"api-request"')) {
      if (cur && cur.e === undefined) cur.e = EFFORT.exec(line)?.[1] ?? null
      continue
    }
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
  const out: Past[] = []
  for (const c of tasks) {
    if (!c.events.length || c.interrupted) continue
    const ev = [c.start, ...c.events].sort((a, b) => a - b)
    let gap = 0
    for (let i = 1; i < ev.length; i++) gap = Math.max(gap, ev[i]! - ev[i - 1]!)
    const dur = c.ms ? c.ms / 1000 : ev[ev.length - 1]! - c.start
    if (dur > 1 && (c.ms || (gap < 600 && !c.asked))) out.push({ d: Math.round(dur * 10) / 10, e: c.e })
  }
  return out
}

/**
 * Effort names where at least half of the user's past tasks at that level (MIN_LEVEL or more) ran past MIN_SHOW_S:
 * a task at one says 'likely 1+ min' in its first minute. Replayed in experiments/first_minute_level.py: right on 61%
 * (Claude Code) and 72% (Codex) of the tasks that show it. Within a level nothing free sorts long from short.
 */
export function longEfforts(past: Past[]): Set<string> {
  const n = [0, 0, 0], long = [0, 0, 0]
  for (const t of past) {
    const l = LEVEL.get(t.e ?? '')
    if (l === undefined) continue
    n[l]!++
    if (t.d > MIN_SHOW_S) long[l]!++
  }
  return new Set([...LEVEL].filter(([, l]) => n[l]! >= MIN_LEVEL && 2 * long[l]! >= n[l]!).map(([e]) => e))
}

/** Same rank rule as experiments/first_minute.py `q`. */
export function quantile(xs: number[], p: number): number {
  const s = [...xs].sort((a, b) => a - b)
  return s[Math.min(s.length - 1, Math.max(0, Math.ceil(p * (s.length + 1)) - 1))]!
}

export const SMOOTH_S = 120   // the band is averaged over elapsed ±2 min, see bounds

/**
 * Done-by bounds (total active seconds) for a task still running at `elapsed`, or null if history is too thin: the
 * median and high end of the past tasks still running, averaged over elapsed ±SMOOTH_S in 10 s steps. Those tasks drop
 * out one at a time, so unsmoothed each quantile stepped up while the clock counted it down, and the minutes shown went
 * 2-4 > 2-5 > 2-4 (live, 2026-12-07/08: the high end turned once every 2 min on screen). The window shrinks evenly to
 * where the band exists (from MIN_SHOW_S, while MIN_HISTORY tasks still run): cut on one side only, it tilts the mean.
 * Replayed (experiments/band_replay.py Part 1b) on Claude Code, Codex and opencode: high end turns 0.3-1.8 per
 * minute -> 0.00-0.03, held 76% each -> 76-77%, same range at 60 s.
 */
export function bounds(elapsed: number, history: number[], hiP = 0.75): { lo: number; hi: number } | null {
  const at = (t: number) => {
    const still = history.filter(d => d > t)
    return still.length < MIN_HISTORY ? null : [quantile(still, LOW_P), quantile(still, hiP)]
  }
  const mid = at(elapsed)
  if (!mid) return null
  let lo = mid[0]!, hi = mid[1]!, n = 1
  for (let k = 10; k <= SMOOTH_S && elapsed - k >= MIN_SHOW_S; k += 10) {
    const later = at(elapsed + k), earlier = at(elapsed - k)!  // earlier exists wherever mid does
    if (!later) break
    lo += earlier[0]! + later[0]!
    hi += earlier[1]! + later[1]!
    n += 2
  }
  return { lo: lo / n, hi: hi / n }
}

const mins = (s: number) => Math.max(1, Math.round(s / 60))
export const CLOCK_S = 600  // remaining hi at or above this also shows a done-by clock time, for tasks you walk away from

/** "~HH:MM" for now + s, rounded up to 5 min: a clock range would read as precision the band doesn't have. */
const doneBy = (now: number, s: number) => {
  const d = new Date(Math.ceil((now + s * 1000) / 300_000) * 300_000)
  return `~${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

/**
 * Status text and the range behind it, recomputed each tick from the tasks still running. That band climbs when a
 * task runs long: under long-tailed durations that is the honest answer. 0.2.4 froze the first range so it counted
 * down; replaying real history, that frozen range held less than half the time while on screen, vs 76% now. A step
 * countdown (0.2.7-0.2.9) held less than this band on both machines and showed 'ETA <1 min' with minutes left, so it
 * was dropped in 0.2.10; the steps are still logged for a refit (experiments/steps_replay.py).
 */
export function status(elapsed: number, history: number[], hiP = 0.75, now = Date.now(), likelyLong = false) {
  // '' = running, nothing to claim yet: renderers draw a bare ⏳, as a blank footer reads as a broken plugin. A long
  // effort gets words, no number: a first-minute range showed the short tasks 11-27x their time left (2026-12-06).
  if (elapsed < MIN_SHOW_S) return { text: likelyLong ? 'likely 1+ min' : '', bounds: null }
  const b = bounds(elapsed, history, hiP)
  if (!b) return { text: `running · ${mins(elapsed)}m`, bounds: b }
  const hi = b.hi - elapsed, lo = b.lo - elapsed  // both > 0: every task in the band ran longer than `elapsed`
  if (hi < 60) return { text: 'ETA <1 min', bounds: b }
  const text = lo < 60 || mins(lo) >= mins(hi) ? `ETA <${mins(hi)} min` : `ETA ${mins(lo)}-${mins(hi)} min`
  // ponytail: active-time band on a wall clock; a pause (question, permission prompt) pushes the real finish later
  return { text: hi >= CLOCK_S ? `${text} · ${doneBy(now, hi)}` : text, bounds: b }
}

/**
 * Of the time a range was on screen, the share in which the task's time left was within the high end shown: the
 * replays' "held", read off the text people saw (rounded minutes). `held` is null when no range ever showed.
 */
export function hitRate(recs: { active: number; shown: [number, string][] }[]) {
  let held = 0, on = 0, tasks = 0
  for (const r of recs) {
    const before = on
    r.shown.forEach(([s, text], i) => {
      const hi = text.match(/^ETA (?:<|\d+-)(\d+) min/)?.[1]
      const e = r.shown[i + 1]?.[0] ?? r.active
      if (!hi || e <= s) return
      on += e - s
      held += Math.max(0, e - Math.max(s, r.active - Number(hi) * 60))  // from when time left fell within hi
    })
    if (on > before) tasks++
  }
  return { tasks, held: on ? held / on : null, minutes: on / 60 }
}
