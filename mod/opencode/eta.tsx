/** @jsxImportSource @opentui/solid */
// greg-eta for opencode: the Claude Code band, beside the session prompt, from opencode's own task history.
import { Database } from 'bun:sqlite'
import { createSignal, onCleanup } from 'solid-js'
import { longEfforts, status } from '../hooks/eta.ts'
import { loadOpencodeHistory } from './history.ts'

function readHistory(home: string, since: number) {
  let db: Database | undefined
  try {
    db = new Database(`${process.env.XDG_DATA_HOME || home + '/.local/share'}/opencode/opencode.db`, { readonly: true })
    return loadOpencodeHistory(db, since)
  } catch { return [] } finally { db?.close() }
}

export default {
  id: 'greg-eta',
  tui: async (api: any) => {
    const home = api.state.path.home
    let history: number[] = [], long = new Set<string>(), since = 0
    const load = () => {
      const h = readHistory(home, since)
      if (!h.length) return  // the db was busy or unreadable just now: keep what we had
      history = h.map(t => t.d); long = longEfforts(h)
      // later reloads start at the oldest task kept: new tasks only push it out, so the whole table is read once
      // shortcut: tasks of a session deleted meanwhile are not refilled from older ones until opencode restarts
      since = h[h.length - 1].start
    }
    load()
    api.event.on('session.idle', load)  // a task just ended: count it
    api.slots.register({
      slots: {
        session_prompt_right: (ctx: any, props: { session_id: string }) => {
          const [now, setNow] = createSignal(Date.now())
          const tick = setInterval(() => setNow(Date.now()), 10_000)
          onCleanup(() => clearInterval(tick))
          // the slot remounts, so elapsed comes from the prompt's timestamp, never from a counter
          const text = () => {
            try {
              const sid = props.session_id
              if (!['busy', 'retry'].includes(api.state.session.status(sid)?.type)) return ''
              const last = [...api.state.session.messages(sid)].reverse().find((m: any) => m.role === 'user')
              if (!last?.time?.created) return ''
              const t = status((now() - last.time.created) / 1000, history, 0.75, now(), long.has(String(last.model?.variant))).text
              return t ? `⏳ ${t}` : '⏳'
            } catch { return '' }
          }
          return <text fg={ctx.theme.textMuted}>{text()}</text>
        },
      },
    })
  },
}
