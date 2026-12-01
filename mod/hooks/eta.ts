// Pure parts: transcript lines -> task durations, and (elapsed, history) -> status text.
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

/**
 * Durations (s) of the finished, uninterrupted tasks in one transcript. Claude Code's turn_duration leaves out
 * waits on the person (permission prompts, questions); a task without one is timed by wall clock and kept only if
 * unasked with gaps under 10 min, as such waits would count.
 */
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
    if (!c.events.length || c.interrupted) continue
    const ev = [c.start, ...c.events].sort((a, b) => a - b)
    let gap = 0
    for (let i = 1; i < ev.length; i++) gap = Math.max(gap, ev[i]! - ev[i - 1]!)
    const dur = c.ms ? c.ms / 1000 : ev[ev.length - 1]! - c.start
    if (dur > 1 && (c.ms || (gap < 600 && !c.asked))) out.push(Math.round(dur * 10) / 10)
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

// Step estimate x these = the range's ends. Fit on 10 tasks by experiments/steps_replay.py (2026-11-28), where they
// held 76% (the band 80% on the same tasks). ponytail: thin fit (one added task moved the low end 0.54 -> 0.43);
// refit as records with steps come in.
export const STEP_LO = 0.43
export const STEP_HI: Record<number, number> = { 0.7: 0.79, 0.75: 0.82, 0.8: 0.84 }  // by the high end's share

/**
 * Time left (s) at this task's own pace: `done` steps finished in this task, the latest at `last` s, `left` to go,
 * counting down from that latest one. Null (the elapsed band shows instead) before a step is done in this task,
 * with none left (work after a plan can run 10 min), or once the countdown has run out.
 */
export function stepsLeft(done: number, left: number, last: number | null, elapsed: number): number | null {
  if (done < 1 || left < 1 || last === null) return null
  const s = left * last / done - (elapsed - last)
  return s > 0 ? s : null
}

/**
 * Status text and the range behind it, recomputed each tick: from the task's steps when `steps` (stepsLeft) has a
 * value, else from the tasks still running. That band climbs when a task runs long: under long-tailed durations
 * that is the honest answer. 0.2.4 froze the first range so it counted down; replaying real history, that frozen
 * range held less than half the time while on screen, vs 76% now. Steps count down without the freeze.
 */
export function status(elapsed: number, history: number[], hiP = 0.75, now = Date.now(), steps: number | null = null) {
  if (elapsed < MIN_SHOW_S) return { text: undefined, bounds: null }
  const s = steps === null ? null : Math.max(steps, 30)  // floored at 30 s, as in the replay
  const b = s === null ? bounds(elapsed, history, hiP) : { lo: elapsed + STEP_LO * s, hi: elapsed + (STEP_HI[hiP] ?? 0.82) * s }
  if (!b) return { text: `running · ${mins(elapsed)}m`, bounds: b }
  const hi = b.hi - elapsed, lo = b.lo - elapsed  // both > 0: every task in the band ran longer than `elapsed`; s >= 30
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
