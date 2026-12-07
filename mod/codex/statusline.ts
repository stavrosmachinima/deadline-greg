// greg-eta for Codex: a status line provider (stdio MCP, newline-delimited JSON-RPC) that puts the Claude Code band
// in the footer, from Codex's own rollout history. Run: node codex/statusline.ts (Node 22.18+ runs .ts as is).
import { homedir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { longEfforts, status } from '../hooks/eta.ts'
import { follow, lastTaskAt, loadCodexHistory, rolloutFor, type Tail } from './rollout.ts'

const HOME = process.env.CODEX_HOME || join(homedir(), '.codex')
const URI = 'ui://greg-eta/footer'
const RUNNING = new Set(['working', 'thinking', 'waiting'])

// Codex drops a status line that answers slowly, so no read ever waits for the history: it loads in the background
// and the old one serves until the new one is ready.
let history: number[] = [], long = new Set<string>()
let loading = false, again = false
function reload() {
  if (loading) { again = true; return }
  loading = true
  // shortcut: full rescan (~1 s on 258 MB, off the read path); cache per file by mtime if that grows
  // an empty result is a scan gone wrong (files archived or unreadable for now), never a history that shrank to 0
  loadCodexHistory(HOME).then(h => { if (h.length) { history = h.map(t => t.d); long = longEfforts(h) } }).finally(() => {
    loading = false
    if (again) { again = false; reload() }
  })
}
reload()

const tails = new Map<string, Tail>()  // thread id -> its rollout file, read up to offset
const running = new Set<string>()

function footer(snap: any): object | null {
  const id = snap?.thread?.id, on = RUNNING.has(snap?.thread?.agent?.state)
  if (!on) {
    if (running.delete(id)) reload()  // a task just ended: count it
    return null
  }
  running.add(id)
  let t = tails.get(id)
  if (!t) {
    const path = rolloutFor(HOME, id)
    if (!path) return null
    t = { path, offset: lastTaskAt(path), rest: Buffer.alloc(0), since: null }
  }
  t = follow(t)
  tails.set(id, t)
  if (t.since === null) return null
  const text = status(Date.now() / 1000 - t.since, history, 0.75, Date.now(), long.has(String(t.effort))).text
  return { type: 'text', props: { color: 'status-progress' }, children: [text ? `⏳ ${text}` : '⏳'] }
}

function answer(m: any): object | undefined {
  switch (m.method) {
    case 'initialize':
      return { protocolVersion: '2025-06-18', capabilities: { tools: {}, resources: {} }, serverInfo: { name: 'greg-eta', version: '0.4.2' } }
    case 'ping': return {}
    case 'tools/list': return {
      tools: [{
        name: 'eta', title: 'greg-eta', description: 'Time left for the running task, from your own task history.',
        inputSchema: { type: 'object', properties: {} },
        _meta: { 'openai/ui': { entrypoints: [{ type: 'statusline', resourceUri: URI }] } },
      }],
    }
    case 'tools/call': return { content: [{ type: 'text', text: 'greg-eta shows in the status line: /statusline > Choose a status line provider.' }] }
    case 'resources/list': return { resources: [{ uri: URI, name: 'greg-eta footer', mimeType: 'application/json' }] }
    case 'resources/templates/list': return { resourceTemplates: [] }
    case 'resources/read': {
      let tree: object | null = null
      try { tree = footer(m.params?._meta?.['com.openai/codex-statusline-state']) } catch { /* any error: empty footer */ }
      return { contents: [{ uri: URI, mimeType: 'application/json', text: JSON.stringify(tree) }] }
    }
  }
}

createInterface({ input: process.stdin }).on('line', line => {
  let m: any
  try { m = JSON.parse(line) } catch { return }
  if (m?.id === undefined) return  // a notification: no reply
  const result = answer(m)
  process.stdout.write(JSON.stringify(result
    ? { jsonrpc: '2.0', id: m.id, result }
    : { jsonrpc: '2.0', id: m.id, error: { code: -32601, message: `unknown method ${m.method}` } }) + '\n')
})
