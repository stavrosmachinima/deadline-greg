import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'
import { HIGH_P, hitRate, longEfforts, status, taskDurations, type Past } from './eta'

const CHUNK = 4 * 1024 * 1024  // $.fs.read's per-call ceiling
const HISTORY_TARGET = 600     // newest tasks to keep; ponytail: newest-first cap, add per-project history if the mix matters
const KEEP_TASKS = 1000        // own records kept in $.store
const ISSUES = 'https://github.com/stavrosmachinima/deadline-greg/issues/new'
// The maintainer's Google Form; answers land in a Sheet. Same form and fields as deadline-greg's /greg feedback.
const FORM = 'https://docs.google.com/forms/d/e/1FAIpQLSehoPc_dO_HPNWwjJiLzisPVlqYWKxJY6OyIbNYntu8_AQrGw/formResponse'
const FORM_FIELDS = ['entry.632699528', 'entry.1294666554', 'entry.574526149'] as const  // message, meta, history
const HISTORY_MAX = 28_000  // encoded bytes; Google answers 413 to a post over ~32 KB (measured 2026-11-27)

// The standing instruction to track steps is a classic SessionStart hook in hooks.json: a managed plugin bypasses
// prompt.context and prompt.compose for user plugins.

type Task = {
  startMs: number
  pausedMs: number
  waiting: number            // permission checks / questions open right now
  waitSince: number
  tools: number
  asked: boolean             // an AskUserQuestion ran: logged for the replays
  todos: [number, number, number][]  // [active s, done, total] at each TaskCreate / TaskUpdate
  todos0: [number, number]           // [done, total] at the start: a plan can carry over from an earlier prompt
  shownLog: [number, string][]       // [active s, text] each time the text changed
  first: { lo: number; hi: number } | null  // the first range shown, logged as `bounds`
  model?: string                     // from the task's first main request
  effort?: string | number
  text: string | undefined
}

// ponytail: module state is lost on a hot reload (a running task loses its ETA until the next prompt); move to $.state if that bites
const band = atom({ plugin: 'greg-eta', key: 'text' } as const, null)

async function show($: any, text: string | undefined) {
  await update($, band, () => text ?? null)
}

let hiP = 0.75
let history: number[] = []
let long = new Set<string>()  // efforts where most past tasks ran past the first minute
let sid = ''
// The Task list belongs to the session, not to one prompt: a plan made in one task is finished in the next.
let created = 0                      // TaskCreate calls this session, less deletes
let completed = new Set<string>()    // step ids marked completed this session
let task: Task | null = null
let last: (Task & { endMs: number }) | null = null  // the task a background job's wake-up turn continues

function activeS(now: number): number {
  return task ? (now - task.startMs - task.pausedMs - (task.waiting ? now - task.waitSince : 0)) / 1000 : 0
}

async function refresh($: any) {
  if (!task || task.waiting) return  // a paused clock keeps what it showed
  const t = activeS(await $.clock.now())
  const r = status(t, history, hiP, Date.now(), long.has(String(task.effort)))
  task.first ??= r.bounds
  if (r.text !== task.text) {
    task.text = r.text
    task.shownLog.push([Math.round(t), r.text ?? ''])
    await show($, r.text)
  }
}

async function readLines($: any, path: string, size: number): Promise<string[]> {
  const lines: string[] = []
  let carry = ''
  for (let off = 0; off < size; off += CHUNK) {
    const parts = (carry + await $.fs.read(path, { offset: off, length: Math.min(CHUNK, size - off) })).split('\n')
    carry = parts.pop() ?? ''
    lines.push(...parts)
  }
  lines.push(carry)
  return lines
}

/** Task durations from the newest transcripts, cached per file in $.store by mtime and size. */
async function loadHistory($: any) {
  const t0 = await $.clock.now()
  const { transcriptPath } = await $.session.info()
  if (!transcriptPath) return
  const root = transcriptPath.split('/').slice(0, -2).join('/')
  const files: { path: string; m: number; s: number }[] = []
  for (const dir of await $.fs.list(root)) {
    if (dir.kind !== 'dir') continue
    for (const f of await $.fs.list(`${root}/${dir.name}`).catch(() => []))
      if (f.kind === 'file' && f.name.endsWith('.jsonl'))
        files.push({ path: `${root}/${dir.name}/${f.name}`, m: f.mtimeMs, s: f.size })
  }
  files.sort((a, b) => b.m - a.m)
  // t: the file's past tasks. Entries from before 0.4.0 hold durations only (d): those files are parsed once more.
  const old = ((await $.store.get('hist')) ?? {}) as Record<string, { m: number; s: number; t?: Past[] }>
  const cache: typeof old = {}
  const past: Past[] = []
  let parsed = 0, bytes = 0
  for (const f of files) {
    if (past.length >= HISTORY_TARGET) break
    let hit = old[f.path]
    if (!hit?.t || hit.m !== f.m || hit.s !== f.s) {
      hit = { m: f.m, s: f.s, t: taskDurations(await readLines($, f.path, f.s)) }
      parsed++; bytes += f.s
    }
    cache[f.path] = hit
    past.push(...hit.t!)
  }
  history = past.map(p => p.d)
  long = longEfforts(past)
  await $.store.set('hist', cache)
  await $.store.set('load', { ms: (await $.clock.now()) - t0, files: Object.keys(cache).length, parsed, mb: Math.round(bytes / 1e6), tasks: past.length })
}

async function startHistory($: any) {
  try { await loadHistory($) } catch (err) { await $.store.set('loadError', String(err)) }
}

// The clock stops while Claude waits on the person (a question, a permission prompt): the history's turn
// durations leave those waits out. Overlapping waits count once.
async function hold($: any, tk: Task) {
  if (tk.waiting++ === 0) tk.waitSince = await $.clock.now()
}
async function release($: any, tk: Task) {
  if (--tk.waiting === 0) tk.pausedMs += (await $.clock.now()) - tk.waitSince
}
async function paused($: any, run: () => Promise<any>) {
  const tk = task
  if (!tk) return run()
  await hold($, tk)
  try { return await run() } finally { await release($, tk) }
}
let held: Task | null = null  // the task a `waiting` session state paused

async function finish($: any, reason: string) {
  const now = await $.clock.now()
  const done = Object.assign(task!, { endMs: now }), active = activeS(now)
  task = null
  last = done
  await show($, undefined)
  const rec = {
    at: done.startMs, active: Math.round(active * 10) / 10, wall: (now - done.startMs) / 1000,
    paused: done.pausedMs / 1000, tools: done.tools, todos: done.todos, todos0: done.todos0, shown: done.shownLog, bounds: done.first,
    asked: done.asked, reason, hiP, session: sid, model: done.model, effort: done.effort,
    v: 2,  // 2 (0.2.9): the clock also pauses on permission prompts
  }
  // ponytail: one key per record; store.set locks and merges one key, so parallel sessions can't drop each other's.
  // A continued task reuses its key. The old 'tasks' key (records before 2026-11-25) is left as it is.
  await $.store.set(`task:${done.startMs}:${sid}`, rec)
  const keys = await taskKeys($)
  for (const k of keys.slice(0, -KEEP_TASKS)) await $.store.delete(k)
}

async function taskKeys($: any): Promise<string[]> {
  return ((await $.store.keys()) as string[]).filter(k => k.startsWith('task:'))
    .sort((a, b) => Number(a.split(':')[1]) - Number(b.split(':')[1]))
}

async function report($: any, withError = true) {
  const load = await $.store.get('load'), err = await $.store.get('loadError')
  const keys = await taskKeys($)
  const recs = await Promise.all(keys.map(k => $.store.get(k)))
  // Records before v 2 timed permission prompts as work (held 54% on the work PC, 76% replayed without them)
  const h = hitRate(recs.filter((t: any) => t?.v >= 2))
  const held = h.held === null ? 'ETA held: no range shown yet'
    : `ETA held ${Math.round(h.held * 100)}% of the time it showed (aim ${Math.round(hiP * 100)}%): ` +
      `${h.tasks} tasks, ${Math.round(h.minutes)} min on screen`
  const last = recs.slice(-8).map((t: any) =>
    `${new Date(t.at).toISOString().slice(5, 16)}  ${(t.active / 60).toFixed(1)}m active, ${t.tools} tools, ` +
    `todos ${t.todos.map((x: number[]) => `${x[1]}/${x[2]}`).join(' ') || '-'}, ` +
    `shown: ${t.shown.map((x: any[]) => x[1]).filter(Boolean).join(' > ') || '-'}`)
  return { text: [`history: ${history.length} tasks; load ${JSON.stringify(load ?? null)}${err && withError ? `; error ${err}` : ''}`,
    `own records: ${keys.length}`, held, ...last].join('\n') }
}

/** The newest whole lines whose form-encoded size fits in `cap` bytes, oldest first. */
function newestLines(lines: string[], cap = HISTORY_MAX): string[] {
  const out: string[] = []
  let size = 0
  for (const line of [...lines].reverse()) {
    size += encodeURIComponent(line).length + 3  // + the encoded newline
    if (size > cap) break
    out.unshift(line)
  }
  return out
}

/** Posts to the feedback form (the error line is left out: it can hold paths); a pre-filled issue link if that fails. */
async function feedback($: any, args: string[]) {
  const withHistory = args[0] === '--history'
  const text = (withHistory ? args.slice(1) : args).join(' ')
  if (!text && !withHistory) return { text: 'Say what: /eta feedback <text>. Add --history to send your task records too.' }
  let version = '?'
  try { version = JSON.parse(await $.fs.read(`${$.plugin.root}/.claude-plugin/plugin.json`)).version } catch {}
  const { sysname, machine } = await $.session.machine()
  const stats = (await report($, false)).text
  const meta = `greg-eta ${version} · ${sysname} ${machine}\n\n${stats}`
  const lines = withHistory
    ? newestLines(await Promise.all((await taskKeys($)).map(async k => JSON.stringify(await $.store.get(k)))))
    : []
  const body = new URLSearchParams([[FORM_FIELDS[0], text], [FORM_FIELDS[1], meta], [FORM_FIELDS[2], lines.join('\n')]])
  let sent = false
  try {
    const r = await $.http.fetch(FORM, { method: 'POST', body: body.toString(),
      headers: { 'content-type': 'application/x-www-form-urlencoded' }, redirect: 'manual' })
    sent = r.status === 200  // a sign-in-only form answers 401, an oversized post 413, a closed one 302 to /closedform
  } catch {}
  if (sent) return { text: `Sent, thanks. Your text, this${withHistory ? ` and ${lines.length} task records` : ''}:\n${meta}` }
  const issue = `${text || 'What happened, and what did you expect?'}\n\n---\ngreg-eta ${version} · ${sysname} ${machine}\n\n` +
    '```\n' + stats + '\n```'
  const url = `${ISSUES}?${new URLSearchParams({ title: `[greg-eta] ${text.slice(0, 60) || 'feedback'}`, labels: 'feedback', body: issue })}`
  const { isCopied } = await $.ui.copy({ text: url })
  return { text: `Couldn't send it. Pre-filled on GitHub instead; check it and submit${isCopied ? ' (link copied)' : ''}:\n${url}` }
}

export const register: Register = (on, options) => {
  hiP = HIGH_P[String(options.optimism)] ?? 0.75

  on('session.start', async ($, e, next) => {
    await show($, undefined)  // $.state outlives a hot reload, the task in module state does not
    await $.command.register({ name: 'eta', description: 'greg-eta: history size, how often the ETA held, and the last tasks, predicted vs actual; /eta feedback <text> to report (--history adds your task records)' })
    $.clock.after(0, () => { void startHistory($) })
    $.clock.every(10_000, () => { void refresh($) })
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId !== undefined) return next(e)
    const now = await $.clock.now()
    if (!e.text.trim() || e.text.startsWith('<task-notification')) {
      // No typed prompt: a background job woke Claude. Same task as greg audit counts it, the idle gap paused.
      if (!task && last) { task = last; task.pausedMs += now - last.endMs; task.text = undefined }
    } else {
      await show($, undefined)
      // /clear swaps the session id (and its Task list) with no session.start, so the step counts reset here
      const id = await $.session.id()
      if (id !== sid) { sid = id; created = 0; completed = new Set() }
      task = { startMs: now, pausedMs: 0, waiting: 0, waitSince: 0, tools: 0, asked: false, todos: [],
        todos0: [completed.size, created], shownLog: [], first: null, text: undefined }
    }
    last = null
    return next(e)
  })

  // Counted in tool.check, not tool.call: a tool.call hook that may match a tool turns off its move to the background.
  on('tool.check', async ($, e, next) => {
    if (task && e.tool_use_id && e.agentId === undefined) {
      task.tools++
      const { taskId, status } = (e.input ?? {}) as { taskId?: string; status?: string }
      if (e.tool === 'TaskCreate') created++
      if (e.tool === 'TaskUpdate' && taskId && status === 'completed') completed.add(taskId)
      if (e.tool === 'TaskUpdate' && taskId && status === 'deleted') { created--; completed.delete(taskId) }
      if (e.tool === 'TaskCreate' || e.tool === 'TaskUpdate') {
        const t = activeS(await $.clock.now())
        task.todos.push([Math.round(t), completed.size, created])
      }
      await refresh($)
    }
    return next(e)
  })

  // Model and effort ride on each model request, not on the session: keep the task's first main one.
  on('turn.step', async function* ($, e, next) {
    if (task && e.agentId === undefined) { task.model ??= e.model; task.effort ??= e.effort }
    return yield* next(e)
  })

  on('tool.call', { tool: 'AskUserQuestion' }, ($, e, next) => {
    if (task && e.agentId === undefined) task.asked = true
    return paused($, () => next(e))
  })

  // Raised only on a change; a permission prompt shows as `waiting` (busy wins while a background agent runs).
  on('session.state', async ($, e, next) => {
    if (e.status === 'waiting' && !held && task) await hold($, held = task)
    else if (e.status !== 'waiting' && held) { const tk = held; held = null; await release($, tk) }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const r = await next(e)
    if (e.agentId === undefined && task) await finish($, e.reason)
    return r
  })

  on('command.run', { command: 'eta' }, ($, e) => {
    const [first, ...rest] = e.args.trim().split(/\s+/)
    return first === 'feedback' ? feedback($, rest) : report($)
  })

  // Our own row above the prompt: a status-line entry gets the engine's warning mark and our name in front.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const text = await read($, band)
    if (text == null || e.props.hasSurvey) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    // Right end of the band, beside the engine's [-] (its five columns at the far right are not ours to draw in)
    return <Box width={e.props.bodyColumns} justifyContent="flex-end"><Text dimColor>{text ? `⏳ ${text}` : '⏳'}</Text></Box>
  })
}
