import { expect, mock, test } from 'claude-code/testing'
import { hitRate, status, taskDurations } from './eta.js'

// 40 tasks of 90, 100, ..., 480 s, plus one asked and one interrupted task that must be filtered out.
const T0 = Date.parse('2026-11-01T00:00:00Z')
const iso = (s: number) => new Date(T0 + s * 1000).toISOString()
const user = (s: number, content: unknown) => JSON.stringify({ type: 'user', timestamp: iso(s), message: { role: 'user', content } })
const asst = (s: number, content: unknown[] = [{ type: 'text', text: 'ok' }]) => JSON.stringify({ type: 'assistant', timestamp: iso(s), message: { content } })
const lines: string[] = []
for (let i = 0; i < 40; i++) lines.push(user(i * 1000, 'task'), asst(i * 1000 + 90 + 10 * i))
lines.push(user(50_000, 'asked'), asst(50_020, [{ type: 'tool_use', name: 'AskUserQuestion', input: {} }]), asst(50_300))
lines.push(user(60_000, 'cut'), asst(60_300), user(60_301, '[Request interrupted by user]'))
lines.push(user(70_000, 'last'), asst(70_000 + 90))  // makes 41 kept tasks; 90 s again
const TRANSCRIPT = lines.join('\n') + '\n'

function world(on: any) {
  const clock = mock.clock(on, { now: 0 })
  const store: Record<string, unknown> = {}
  on('store.get', (_: any, e: any) => ({ value: store[e.key] }))
  on('store.set', (_: any, e: any) => { store[e.key] = e.value; return { value: undefined } })
  on('store.delete', (_: any, e: any) => { delete store[e.key]; return { value: undefined } })
  on('store.keys', () => ({ value: Object.keys(store) }))
  const ids = { session: 's1' }
  on('session.id', () => ({ value: ids.session }))
  on('tool.check', () => ({ decision: 'allow' }))
  on('session.info', () => ({ value: { transcriptPath: '/p/proj/s.jsonl' } }))
  on('fs.list', (_: any, e: any) => ({
    value: e.path === '/p'
      ? [{ name: 'proj', kind: 'dir', size: 0, mtimeMs: 0, isLink: false }]
      : [{ name: 's.jsonl', kind: 'file', size: TRANSCRIPT.length, mtimeMs: 1, isLink: false }],
  }))
  on('fs.read', (_: any, e: any) => ({ value: TRANSCRIPT.slice(e.offset ?? 0, (e.offset ?? 0) + (e.length ?? TRANSCRIPT.length)) }))
  on('command.register', () => ({ value: { command: 'eta' } }))
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('turn.start', (_: any, e: any) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('session.state', (_: any, e: any) => ({ status: e.status }))
  const records = () => Object.keys(store).filter(k => k.startsWith('task:')).map(k => store[k] as any)
  return { clock, store, records, ids }
}

const BAND = {
  plugin: 'greg-eta', component: 'AbovePrompt', surface: 'terminal',
  props: { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 5, bodyColumns: 80, scroll: { offset: 0, bodyRows: 5 }, view: {}, rows: [] },
} as const

/** The band's text, or undefined when the mod draws nothing of its own. */
async function band($: any): Promise<string | undefined> {
  const ui = await $.ui.mount(BAND)
  const t = await ui.find({ type: 'Text', text: /ETA|running/ })
  await ui.unmount()
  return t?.text
}

test('range follows the tasks still running, none past the history; task logged', async ($, on) => {
  const { clock, store, records, ids } = world(on)
  on('tool.call', () => ({ result: {} }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  expect((store.load as any).tasks).toBe(41)

  await $.turn.start({ text: 'do it', turnId: 't1' })
  await clock.advance(50_000)
  expect(await band($)).toBe(undefined)        // nothing in the first minute
  await clock.advance(10_000)                  // 60 s: all 41 tasks > 60 s; median 280, 75% 390
  expect(await band($)).toBe('⏳ ETA 4-6 min')
  // 200 s: tasks still running have median 350, 75% 420. A frozen 60 s band said 'ETA 1-3 min' here: right less
  // than half the time in a replay of real history (bug report 2026-11-26, the band hit '<1 min' with 4.6 min left).
  await clock.advance(140_000)
  expect(await band($)).toBe('⏳ ETA 3-4 min')
  for (const [i, input] of [{ subject: 'a' }, { subject: 'b' }, { subject: 'c' }, { taskId: '3', status: 'deleted' }, { taskId: '1', status: 'completed' }].entries())
    await $.tool.check({ tool: 'subject' in input ? 'TaskCreate' : 'TaskUpdate', input, tool_use_id: `t${i}` } as any)
  await $.tool.check({ tool: 'Bash', input: {}, tool_use_id: 'u2', agentId: 'sub' } as any)  // a subagent's call: not counted
  await $.tool.check({ tool: 'Bash', input: {} } as any)                                   // a query, not a call: not counted
  await clock.advance(200_000)                 // 400 s: only 8 past tasks ran this long, too few for a range
  expect(await band($)).toBe('⏳ running · 7m')

  await $.turn.complete({ answer: 'done', durationMs: 0, isAborted: false, turnId: 't1', reason: 'answer' })
  expect(await band($)).toBe(undefined)
  // A later prompt finishes a step the first one planned: counts carry over within the session.
  await $.turn.start({ text: 'continue', turnId: 't1b' })
  await $.tool.check({ tool: 'TaskUpdate', input: { taskId: '2', status: 'completed' }, tool_use_id: 't9' } as any)
  await $.turn.complete({ answer: 'done', durationMs: 0, isAborted: false, turnId: 't1b', reason: 'answer' })
  expect(records().find(r => r.tools === 1).todos).toEqual([[0, 2, 2]])

  // /clear: a new session id under the same process, no session.start; counts start over.
  ids.session = 's2'
  await $.turn.start({ text: 'fresh', turnId: 't1c' })
  await $.tool.check({ tool: 'TaskCreate', input: { subject: 'x' }, tool_use_id: 't10' } as any)
  await $.turn.complete({ answer: 'done', durationMs: 0, isAborted: false, turnId: 't1c', reason: 'answer' })
  expect(records().find(r => r.session === 's2').todos).toEqual([[0, 0, 1]])

  const rec = records().find(r => r.tools === 5)
  expect(rec.active).toBe(400)
  expect(rec.session).toBe('s1')
  expect(rec.asked).toBe(false)
  expect(rec.tools).toBe(5)
  expect(rec.todos).toEqual([[200, 0, 1], [200, 0, 2], [200, 0, 3], [200, 0, 2], [200, 1, 2]])
  expect(rec.bounds).toEqual({ lo: 280, hi: 390 })  // the first range shown, comparable with records before 0.2.5
})

/** TaskCreate / TaskUpdate as the main thread sends them, each with its own tool_use_id. */
function steps($: any) {
  let n = 0
  const call = (tool: string, input: object) => $.tool.check({ tool, input, tool_use_id: `s${n++}` } as any)
  return {
    create: async (k: number) => { for (let i = 0; i < k; i++) await call('TaskCreate', { subject: `s${i}` }) },
    done: (taskId: string) => call('TaskUpdate', { taskId, status: 'completed' }),
  }
}

test('steps count the ETA down; the elapsed band before the first, after the last, and once the countdown runs out', async ($, on) => {
  const { clock } = world(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  const s = steps($)
  await $.turn.start({ text: 'plan it', turnId: 't6' })
  await s.create(5)
  await clock.advance(60_000)
  expect(await band($)).toBe('⏳ ETA 4-6 min')     // a plan, no step done yet: the elapsed band
  await clock.advance(40_000)
  await s.done('1')                               // 100 s a step
  await clock.advance(100_000)
  await s.done('2')                               // 200 s, 3 left: 300 s; x0.43 / x0.82
  expect(await band($)).toBe('⏳ ETA 2-4 min')     // the elapsed band says 3-4 here
  await clock.advance(100_000)
  await s.done('3')                               // 300 s, 2 left: 200 s
  expect(await band($)).toBe('⏳ ETA 1-3 min')     // band: 'running · 5m'
  await clock.advance(50_000)
  expect(await band($)).toBe('⏳ ETA 1-2 min')     // counts down between steps: 150 s
  await clock.advance(160_000)                    // 510 s: the 200 s ran out with no step done
  expect(await band($)).toBe('⏳ running · 9m')
  await clock.advance(10_000)
  await s.done('4')                               // 520 s, 1 left: 130 s
  expect(await band($)).toBe('⏳ ETA <2 min')
  await clock.advance(10_000)
  await s.done('5')                               // all done: the wrap-up after a plan can run 10 min
  expect(await band($)).toBe('⏳ running · 9m')
})

test("a plan carried over from an earlier prompt: only this task's steps set its pace", async ($, on) => {
  const { clock, records } = world(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  const s = steps($)
  await $.turn.start({ text: 'plan it', turnId: 't7' })
  await s.create(4)
  await clock.advance(10_000)
  await s.done('1')
  await s.done('2')
  await $.turn.complete({ answer: 'half', durationMs: 0, isAborted: false, turnId: 't7', reason: 'answer' })
  await $.turn.start({ text: 'go on', turnId: 't8' })
  await clock.advance(60_000)
  expect(await band($)).toBe('⏳ ETA 4-6 min')     // two done, but not in this task: the elapsed band
  await clock.advance(60_000)
  await s.done('3')                               // 1 step in 120 s, 1 left; counting all 3 would say '<1 min'
  expect(await band($)).toBe('⏳ ETA <2 min')
  await $.turn.complete({ answer: 'done', durationMs: 0, isAborted: false, turnId: 't8', reason: 'answer' })
  expect(records().map(r => r.todos0)).toEqual([[0, 0], [2, 4]])  // done / total at the start, for refitting
})

test('a task records the model and effort of its first main request', async ($, on) => {
  const { clock, records } = world(on)
  on('turn.step', async function* (_: any, e: any) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null } as any
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  await $.turn.start({ text: 'go', turnId: 't5' })
  const step = async (e: any) => { for await (const _ of $.turn.step({ turnId: 't5', messageCount: 1, ...e })) {} }
  await step({ index: 0, model: 'claude-haiku-5-5', effort: 'low', agentId: 'sub' })  // a subagent's: not the task's
  await step({ index: 0, model: 'claude-opus-5-5', effort: 'xhigh' })
  await step({ index: 1, model: 'claude-opus-5-5', effort: 'high' })
  await $.turn.complete({ answer: 'done', durationMs: 0, isAborted: false, turnId: 't5', reason: 'answer' })
  expect(records()[0]).toMatchObject({ model: 'claude-opus-5-5', effort: 'xhigh' })
})

test('the clock pauses while Claude waits on a question', async ($, on) => {
  const { clock, store, records } = world(on)
  on('tool.call', async () => { await clock.advance(300_000); return { result: {} } })  // the person takes 5 min
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  await $.turn.start({ text: 'ask me', turnId: 't2' })
  await clock.advance(20_000)
  await $.tool.call({ tool: 'AskUserQuestion', questions: [] } as any)
  await clock.advance(10_000)
  await $.turn.complete({ answer: 'done', durationMs: 0, isAborted: false, turnId: 't2', reason: 'answer' })
  const rec = records()[0]
  expect(rec.asked).toBe(true)
  expect(rec.active).toBe(30)
  expect(rec.paused).toBe(300)
})

// turn_duration leaves out permission-prompt waits, so the live clock must too (work PC, 2026-12-01: held 54%).
test('the clock pauses while the session waits on a permission prompt, overlapping a question once', async ($, on) => {
  const { clock, records } = world(on)
  on('tool.call', async () => {   // a question whose dialog the session also reports as waiting
    await $.session.state({ status: 'waiting', waitingFor: 'dialog open' } as any)
    await clock.advance(60_000)
    await $.session.state({ status: 'busy' } as any)
    return { result: {} }
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  await $.session.state({ status: 'waiting', waitingFor: 'permission prompt' } as any)  // no task yet: nothing
  await $.session.state({ status: 'busy' } as any)
  await $.turn.start({ text: 'push it', turnId: 't9' })
  await clock.advance(20_000)
  await $.session.state({ status: 'waiting', waitingFor: 'permission prompt' } as any)
  await clock.advance(300_000)   // the person approves after 5 min
  await $.session.state({ status: 'busy' } as any)
  await clock.advance(10_000)
  await $.tool.call({ tool: 'AskUserQuestion', questions: [] } as any)
  await clock.advance(5_000)
  await $.turn.complete({ answer: 'done', durationMs: 0, isAborted: false, turnId: 't9', reason: 'answer' })
  const rec = records()[0]
  expect(rec.active).toBe(35)
  expect(rec.paused).toBe(360)
})

test('history keeps a task Claude Code timed, despite a long gap or a question; the wall-clock fallback drops it', () => {
  const td = (s: number, ms: number) => JSON.stringify({ type: 'system', subtype: 'turn_duration', timestamp: iso(s), durationMs: ms })
  const ask = [{ type: 'tool_use', name: 'AskUserQuestion', input: {} }]
  const gap = [user(0, 'push'), asst(10), asst(900), td(905, 80_000)]           // 15 min on a permission prompt
  const asked = [user(1000, 'ask'), asst(1010, ask), asst(1300), td(1305, 120_000)]
  expect(taskDurations(gap)).toEqual([80])
  expect(taskDurations(asked)).toEqual([120])
  expect(taskDurations(gap.slice(0, 3))).toEqual([])    // no turn_duration: the wait would count, drop it
  expect(taskDurations(asked.slice(0, 3))).toEqual([])
})

test('a background job waking Claude continues the task, idle time paused', async ($, on) => {
  const { clock, store, records } = world(on)
  on('tool.call', () => ({ result: {} }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  await $.turn.start({ text: 'run it in the background', turnId: 't3' })
  await clock.advance(5_000)
  await $.turn.complete({ answer: 'started', durationMs: 0, isAborted: false, turnId: 't3', reason: 'answer' })
  await clock.advance(120_000)                 // the job runs, Claude idle
  await $.turn.start({ text: '', turnId: 't4' })  // the engine starts a wake-up turn with no typed text
  await clock.advance(10_000)
  await $.turn.complete({ answer: 'ok', durationMs: 0, isAborted: false, turnId: 't4', reason: 'answer' })
  const tasks = records()
  expect(tasks.length).toBe(1)
  expect(tasks[0].active).toBe(15)
  expect(tasks[0].paused).toBe(120)
})

test('long bands add a done-by clock time, short ones do not', async () => {
  const now = new Date(2026, 10, 27, 15, 0, 0).getTime()  // local 15:00
  expect(status(60, Array(41).fill(1800), 0.75, now).text).toBe('ETA <29 min · ~15:30')
  expect(status(60, Array(41).fill(300), 0.75, now).text).toBe('ETA <4 min')
})

test('hit rate: share of the time a range showed that the task ended by its high end', () => {
  expect(hitRate([
    // held all along: 300 s left of the 5 min shown at 60 s, then 100 s left of 3 min at 200 s (clock suffix ignored)
    { active: 300, shown: [[60, 'ETA 2-5 min'], [200, 'ETA <3 min · ~18:40']] },
    // missed: 340 s left at 60 s against 3 min; `running` is no range
    { active: 400, shown: [[60, 'ETA 1-3 min'], [120, 'running · 2m']] },
    { active: 30, shown: [] },
  ])).toEqual({ tasks: 2, held: 0.8, minutes: 5 })
  // the claim gets true while it stays on screen: 'ETA <1 min' from 0 s on a 120 s task holds its last 60 s of 120
  expect(hitRate([{ active: 120, shown: [[0, 'ETA <1 min']] }]).held).toBe(0.5)
  expect(hitRate([]).held).toBe(null)
})

/** Stand-in for Google's form: each post's three fields, read by the form's own entry ids. */
function form(on: any, status: number) {
  const posts: { message: string; meta: string; history: string }[] = []
  on('http.fetch', (_: any, e: any) => {
    const q = new URLSearchParams(e.init.body)
    posts.push({ message: q.get('entry.632699528') ?? '', meta: q.get('entry.1294666554') ?? '', history: q.get('entry.574526149') ?? '' })
    return { value: { status, ok: status === 200, headers: {}, text: '' } }
  })
  return posts
}
const typed = { origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 80 } } as const
const machine = () => ({ value: { sysname: 'Linux', release: '6', machine: 'x86_64', packageManagers: [], runtimes: [] } })

test('/eta feedback: posts text and stats to the form; --history adds own records; bare sends nothing', async ($, on) => {
  const { clock, store } = world(on)
  const posts = form(on, 200)
  on('session.machine', machine)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  store.loadError = 'ENOENT /home/me/secret-project'
  const out = await $.command.run({ command: 'eta', args: 'feedback band  felt slow', ...typed })
  expect(out.text).toContain('Sent, thanks')
  const first = posts[0]!
  expect(first.message).toBe('band felt slow')
  expect(first.meta).toContain('greg-eta ? · Linux x86_64')
  expect(first.meta).toContain('history: 41 tasks')
  expect(first.meta).toContain('ETA held: no range shown yet')
  expect(first.history).toBe('')
  expect(JSON.stringify(first)).not.toContain('secret-project')

  store['task:1:s1'] = { at: 1, active: 30, tools: 2, todos: [], shown: [] }
  expect((await $.command.run({ command: 'eta', args: 'feedback --history', ...typed })).text).toContain('1 task records')
  expect(posts[1]!.message).toBe('')
  expect(JSON.parse(posts[1]!.history).tools).toBe(2)

  // Past Google's ~32 KB limit: only the newest records that fit under 28,000 encoded bytes go.
  for (let i = 2; i < 302; i++) store[`task:${i}:s1`] = { at: i, active: 30, tools: 2, todos: [], shown: [[1, 'ETA <4 min']], pad: 'x'.repeat(100) }
  await $.command.run({ command: 'eta', args: 'feedback --history', ...typed })
  const big = posts[2]!.history, kept = big.split('\n')
  expect(kept.length).toBeGreaterThan(100)
  expect(kept.length).toBeLessThan(301)
  expect(encodeURIComponent(big).length).toBeLessThanOrEqual(28_000)
  expect(JSON.parse(kept[kept.length - 1]!).at).toBe(301)

  expect((await $.command.run({ command: 'eta', args: 'feedback', ...typed })).text).toContain('Say what')
  expect(posts.length).toBe(3)
})

test('/eta feedback: the form refuses, so a pre-filled issue link, copied, no error line', async ($, on) => {
  const { clock, store } = world(on)
  const posts = form(on, 401)
  const copied: string[] = []
  on('ui.copy', (_: any, e: any) => { copied.push(e.text); return { value: { isCopied: true } } })
  on('session.machine', machine)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.settle()
  store.loadError = 'ENOENT /home/me/secret-project'
  const out = await $.command.run({ command: 'eta', args: 'feedback band  felt slow', ...typed })
  const url = out.text!.split('\n').pop()!
  expect(posts.length).toBe(1)
  expect(out.text).toContain("Couldn't send it")
  expect(out.text).toContain('(link copied)')
  expect(copied).toEqual([url])
  const q = new URL(url).searchParams
  expect(q.get('title')).toBe('[greg-eta] band felt slow')
  expect(q.get('labels')).toBe('feedback')
  expect(q.get('body')).toContain('band felt slow')
  expect(q.get('body')).toContain('greg-eta ? · Linux x86_64')  // test fs.read serves no plugin.json
  expect(q.get('body')).toContain('history: 41 tasks')
  expect(url).not.toContain('secret-project')
  expect((await $.command.run({ command: 'eta', args: '', ...typed })).text).toContain('secret-project')  // plain /eta keeps it
})
