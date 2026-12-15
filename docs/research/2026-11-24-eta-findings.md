# ETA research findings, 2026-11-24 (handoff for deadline-greg wave 2)

Question asked: can the finish time of a series of LLM agent tasks be predicted reliably (not 100%, but with a high
probability)? This note is the result and what it means for `/greg`. Recommendations are marked as such; the user
decides.

## Verdict

- **Up front (before the task starts): no useful ETA**, at any target from 75% to 90%. Honest bounds come out 5-15x
  the real time. The cause is missing information, not dice: what decides the length (how many steps the task really
  needs) only shows up while it runs. Lowering the target shrinks the number, not the ignorance.
- **In flight, with a known step total: usable.** After 3 of 10 steps, an 80% bound is ~2.7x the real time; at
  halfway ~2x. This needs a denominator (how many steps in total). For one `/greg` task, that is the agent's own
  `Greg estimate: N tool calls` line. Tested only with consecutive tasks standing in for steps, never with a real
  declared plan.
- **Correction to earlier claims:** the "~30x noise floor" was the extreme. Re-runs of one task differ ~2x typically
  (arXiv 2604.22750). So the wave-2 spec's "that ceiling is noise inside each task" is wrong; it is missing
  information at prompt time.

## Numbers (author's local Claude Code transcripts)

Data: 1,049 tasks (turns), 36 projects; same filters as `greg audit`; fit on the first 70% of time, test on the
last 30%. "Cover" = how often the bound held; "x actual" = median of bound / real time. Scripts and frozen output:
`experiments/series_eta.py` -> `experiments/results/series_eta.txt`, `experiments/lower_target.py` ->
`experiments/results/lower_target.txt`. Reruns drift a little as transcripts grow.

| When | Target | Cover | Bound x actual |
|---|---|---|---|
| Up front, 1 task | 90% (442 s) | 95% | 14.8x |
| Up front, 1 task | 80% (224 s) | 91% | 7.5x |
| Up front, 1 task | 75% (171 s) | 87% | 5.7x |
| Up front, 1 task | typical x 2.9 (158 s) | 86% | 5.3x |
| Up front, 10 tasks summed | 90% | 100% | 7.7x |
| Up front, 20 tasks summed | 90% | 100% | 5.9x |
| In flight, 3 of 10 done | 80% | 91% | 2.7x |
| In flight, 3 of 10 done | 90% | 95% | 4.6x |
| In flight, 5 of 10 done | 80% | 100% | 2.0x |

- Point ETA (typical time) misses by 2.9x for one task, still 2.4x for 20 summed: tasks in one project share a pace
  (log-pace correlation 0.83, 20 projects), so sums average out slower than independent tasks would.
- At the 80% up-front figure, 2 in 3 tasks finish in under a fifth of it.
- "Multiply the guess by the typical miss" (x2.9) lands on the 75% figure: same idea, same result.
- In-flight method: remaining = steps left x average time per finished step x a factor fitted on history.
- Caveats: in-flight tests rest on 22-23 series. The test period's tasks ran shorter than the fit period's (the 50%
  figure held 72% of the time), so coverage holds only while the task mix stays similar.
- The user's logs have 0 TodoWrite/Task calls: declared-plan data can't be mined from old logs; it has to be logged.

## Ideas from the user, and the recommendation on each

1. *"Target 75-80%, that's still useful."* Right for a **deadline**, not for an ETA. Recommendation: when `/greg`
   gets no time, set the deadline to the 80% figure of this project's history (fall back to all projects when the
   project has few tasks). A deadline only has to be safe, so the width costs little.
2. *"We know we miss by 2.3-2.9x, so add that."* Same as (1); see the table.
3. *"Don't predict small tasks."* You only know a task was small after it ends. Same instinct, workable form: show no
   ETA at the start; show one only after 3+ steps, only when the agent declared a step total.

## The product the user wants (stated 2026-11-24; this sets the direction)

The project was never about predicting before a task starts. The vision: a Claude Code plugin, installed like
caveman, that shows an ETA from the **first minute** of a task at ~70-75% probability, in a banner/tag at the side of
the terminal, **refined every minute** and as steps complete.

What the data says (`experiments/first_minute.py` -> `experiments/results/first_minute.txt`; only tasks still
running at that minute; elapsed time is the only input):

| Elapsed | Tasks still running | 75% "done by" | Held | Time left shown vs real, median |
|---|---|---|---|---|
| 1 min | 27% | 6.7 min | 81% | 5.7 vs 1.7 min (3.4x) |
| 2 min | 17% | 9.6 min | 81% | 7.6 vs 1.9 min (3.9x) |
| 5 min | 8% | 14.5 min | 79% | 9.5 vs 3.3 min (2.9x) |
| 10 min | 3% | 23.2 min | 70% | 13.2 vs 6.6 min (2.3x) |

- Honest: a 75% figure from elapsed time alone holds ~80%; a 70% figure held 70-75%.
- But it is pessimistic (shows ~3-4x the real time left), the same for every task at a given minute, and it **grows**
  as the task runs (5.7 -> 7.6 -> 9.5 -> 13.2 min left). Refreshed every minute on elapsed time alone, the banner
  counts up. Long-tailed durations: the longer a task has run, the longer it likely has left.
- Tool calls so far barely change it (busier and quieter tasks got similar bounds at 1 and 2 min).
- What makes it count down is a progress signal: steps done / steps total. A TodoWrite plan is the natural one; the
  plugin would ask the agent to keep one (the user's logs have 0 today). With a total, own pace narrows fast (series
  stand-in above: after 3 of 10 steps the 80% bound is ~2.7x the actual, by halfway ~2x). Untested on real plans;
  risk: agents add or drop todos mid-task, so the total moves.
- 73% of tasks finish inside the first minute: show nothing before 60 s.
- Banner: feasible on Claude Code 2.1.331 as a mod (a plugin with a hooks module, per the bundled plugin-authoring
  skill): a status-line entry (`$.ui.status(text)`), a band above the prompt, or a pane beside the chat (an
  unrequested pane seats only at 110-144+ terminal columns). Refresh on a timer (`$.clock`) and on each tool call or
  TodoWrite. Ships from a GitHub marketplace (`/plugin install <mod> --marketplace <owner>/<repo>`). Unverified: the
  oldest Claude Code version that runs mods, and how caveman packages itself.

## Agreed design (the user agreed 2026-11-24)

Display
- One status-line entry showing only the range of time left: `ETA 2-5 min`. No step count, no percent. Low end =
  the typical case (50%), high end = 75-80%, both measured.
- Nothing for the first 60 s. Refreshed every minute and at every completed step.
- ~~Never climbs: once elapsed time passes the high end, show `running long · 8m` instead of a bigger ETA.~~
  Reversed in 0.2.5 (the user agreed 2026-11-27): it froze the first range, which then held 48% of the time. The
  range is now recomputed each tick and climbs when a task runs long; see Band calibration (2026-11-27) below.
- The clock pauses while Claude waits on a question (AskUserQuestion). Not on permission prompts: no hook sees
  that wait (it runs after `tool.check`), and the history's turn durations count it too, so leaving it in matches.
- Optimism = which percentiles the two ends use (a cautious / balanced / bold setting), never a hand-set multiplier
  on the number. Self-tuning: log predicted vs actual per task; if the high end held well above its target, tighten
  it (and the reverse).
- Optional: Greg's voice in the entry.

Implementation: a Claude Code mod (a plugin with a TypeScript hooks module; see the bundled plugin-authoring skill)
- Listen: prompt submit = task start; each tool call = a step; TodoWrite = steps done / total (used inside the
  estimate, not shown); end of turn = task end.
- Estimate: one pure function (elapsed, steps done / total, step times, history) -> (low, high). With a plan: steps
  left x own pace x factors fitted on history. Without: elapsed-time table from history (`experiments/first_minute.py`).
- Show: `$.ui.status(text)`, refreshed on a `$.clock` timer and on tool calls.
- Store: predicted vs actual per task in `$.store`; refit from it.
- Nudge: one line added to the system prompt asking for a TodoWrite list on multi-step work, with an off switch.
- History from day one by reading past transcripts (like `greg audit`), local only, if `$.fs` can read
  `~/.claude/projects`.
- Rejected: a classic statusLine script + Python hooks (users must edit settings.json; clashes with status lines they
  already have); the agent's own ETA (agents' own intervals cover at most 47%, BAGEN).

Prototype first (~half a day), then write the plan:
1. Mod spike: a status entry updating on a timer in 2.1.331; the oldest Claude Code version that runs mods; whether
   `$.fs` can read past transcripts.
2. Plan spike: ~20 real tasks with the nudge. Does the TodoWrite total stay put? Rerun the own-pace check on real
   plans. Too much drift -> ship the no-plan version (since 0.2.5 its range climbs; `running long` is gone).

### Spike 1 results (2026-11-25): done, mod in `mod/` (`greg-eta`)

- Status entry on a timer: works in 2.1.331 interactive (driven in tmux). A 97 s task showed nothing for 60 s, then
  `ETA 2-5 min`, then `ETA 1-4 min`, cleared at the end; record written. Pessimistic as expected (done before the
  low end). The engine drew the status entry as `⚠ greg-eta: ETA 2-5 min` (its warning glyph and our name). The
  user prefers a clock and the bare range, so it is now a band above the prompt (`ui.render` on `AbovePrompt`,
  text in `$.state`): `⏳ ETA 2-5 min`, verified live; the engine adds a `[-]` collapse mark at the right.
- Oldest version: mods were added in 2.1.287 (changelog). Many mod fixes since; 2.1.331 is the only one tested.
- `$.fs` reads `~/.claude/projects` (found via `$.session.info().transcriptPath`, no home dir guess). Newest files
  first until 600 tasks: cold 4.3 s for 479 MB / 330 files, in the background after session start; then cached
  per file (mtime + size) in `$.store`: 161 ms.
- Found and fixed while testing on real runs:
  - The nudge can't go in `prompt.compose`: a managed plugin (`cc-plugin-sec-default`) answers that event without
    passing it down. It now rides as `prompt.submit` context beside each typed prompt.
  - A task whose command went to the background ended its turn at 4.6 s and the wake-up turn was ignored. A
    `<task-notification` turn now reopens the last task (idle gap paused) and updates its record, as `greg audit`
    counts it.
- Tests: `cd mod && claude plugin test .` (3 tests: range + never-climbs + running long + record; pause on a
  question; wake-up continuation). A mutation check (drop the AskUserQuestion filter) fails them. In 0.2.5 the
  first test checks a range that follows the tasks still running instead, and a test for the logged model and
  effort was added.
- `/eta` prints history size, load stats and the last 8 records (shown ranges vs actual, TodoWrite done/total).
- Not built yet, on purpose: the plan-based estimator (waits for spike 2 data), self-tuning, Greg's voice. The
  plan-based estimator shipped in 0.2.7 (see Step countdown below).

### Spike 2 (open): needs the mod in daily use

The mod already logs every TodoWrite `[active s, done, total]` per task with the nudge on. It needs ~20 real
multi-step tasks, so it has to be installed for normal sessions: `claude plugin marketplace add <repo>` with a
`.claude-plugin/marketplace.json` pointing at `./mod` (edits then reach sessions via `/reload-plugins`). Then: does
the total stay put, and does own pace (steps left x pace x factor) beat the elapsed table on these records.

Installed 2026-11-25: marketplace `greg` (repo root), `claude plugin install greg-eta@greg --scope user`, reading
from `mod/`. Sessions actually run a cached copy (`~/.claude/plugins/cache/greg/greg-eta/<version>`), so every
change needs a version bump in `plugin.json` and then `claude plugin marketplace update greg` plus
`claude plugin update greg-eta@greg` (now 0.2.11). Option `optimism=balanced` (`nudge` was removed in 0.2.11). A fresh
`claude -p "/eta"` session loads it. The installed copy keeps its own store,
`~/.claude/plugins/store/greg-eta_greg-*.json` (keys `hist`, `load`, `tasks`); the dev copy's `greg-eta_inline-*`
is separate. Since the 2026-11-25 review each record is its own key `task:<startMs>:<session id>` (parallel
sessions dropped each other's under one shared list); the 12 earlier records stay in the old `tasks` key, so the
analysis reads both keys in both files. Records now carry `session` and `asked`, and since 0.2.5 the `model` and
`effort` of the task's first main request.

Todo tools (2026-11-25): this build offers no TodoWrite or Task tools by default (0 calls since Nov 1). Setting
`CLAUDE_CODE_ENABLE_TODO_TOOLS=1` (now in `~/.claude/settings.json` `env`) brings back TaskCreate/TaskUpdate/TaskGet/TaskList,
as deferred tools behind ToolSearch. The per-prompt nudge is gone (the user's call: "I want it standard always").
A standing instruction now goes in once per session, the way ponytail does it: a classic `SessionStart` command
hook in `mod/hooks/hooks.json` (startup|resume|clear|compact). `prompt.context` and `prompt.compose` are no use
here: `cc-plugin-sec-default` bypasses both for user-tier plugins (debug log: `prompt.context bypassed`). The
`nudge` option turned it off (`CLAUDE_PLUGIN_OPTION_NUDGE`); 0.2.11 removed the hook and the option. Each
TaskCreate/TaskUpdate adds a `todos` snapshot `[active s, done, total]`. Counts are per session, like the Task
list, so a plan made in one prompt and finished in the next reads right. `/clear` gives a new session id (and Task list) without `session.start`, so the counts reset on a changed id in `turn.start`. Verified live: `[2,0,1] ... [6,2,2]`. Spike 2 finding to report: how often Claude
calls them on multi-step tasks (records with todos ÷ records with, say, 5+ tools and 60+ s active). Progress: `/eta` prints the
record count. The analysis comes when about 20 records exist with todos
and at least 60 s active. Drop the short `-p` smoke-test records.

Also
- The deadline spec (2026-11-24) becomes optional or a later layer; the default-deadline idea (80% figure) belongs
  there.
- No up-front ETA anywhere.

## Band calibration (2026-11-27): the range now climbs; effort tested

Trigger: a bug report (2026-11-26). A 480 s Opus review showed `ETA 2-4 min` at 70 s, `ETA <1 min` at 204 s with
4.6 min left, then `running long` for 3 min. Numbers below: `experiments/band_replay.py` ->
`experiments/results/band_replay.txt`. It replays the 600 tasks the mod loads (its Python port gives the same
durations as the mod on all 341 cached files): each of the 176 tasks over 60 s, every 10 s, against the other tasks.
"Held" = the high end covered the real end, over ticks showing a number (target 75%). Reruns drift: tasks still
running count with their time so far (as in the mod). Held figures move by about a point; climbs per task more
(3.3 here, 2.5 in a rerun minutes later).

- **Cause: "never climbs" froze the first range.** 0.2.4 showed `min(shown, fresh)`. History is fixed per session,
  and the range of the tasks still running only rises with elapsed time, so the minimum was always the first range
  shown. It never tightened: it counted down from the first guess to `<1 min`, then `running long`.
- **Fix, shipped in 0.2.5 (commit b982388): recompute the range each tick.** It climbs when a task runs long. Under
  long-tailed durations that is the honest answer (the first-minute table above grows the same way).

| Rule | Held | No number | `<1 min` with 2+ min left | Climbs per task |
|---|---|---|---|---|
| 0.2.4: first range, only shrinks | 48% | 47% of ticks | 22% of tasks | 0 |
| 0.2.5: recomputed each tick | 76% | 27% | 0% | 3.3 |
| 0.2.4, re-anchored once its high end is passed | 61% | 17% | 6% | 0.7 |
| 0.2.4 with the high end at 95% | 79% | 14% | 3% | 0 |
| 0.2.5, recomputed once a minute | 73% | 26% | 0% | 1.9 |

- The rules differ only on long tasks: tasks that end by 4 min are held 100% under every rule. 4-6.5 min: 0.2.4 64%,
  0.2.5 98%, re-anchored 87%. Over 6.5 min: 0.2.4 0%, 0.2.5 59%, with a number on 61% of ticks (past the history,
  under 20 past tasks that long, it shows `running · 7m`).
- Elapsed time alone can't give a range that holds ~75% and never climbs. A frozen range needs the 95% figure to
  hold, and that reads `ETA 2-18 min` at 60 s. Recomputing once a minute still climbs ~2 times per task.
- On this history 0.2.5 shows, at 1 to 8 min elapsed: 2-5, 3-6, 3-9, 4-10, 3-9, 6-13, 6-12, 6-11 min left.
- `running long` is gone: under 0.2.5 the high end is always ahead of elapsed time.

Effort and model (the user asked: a separate history per model and effort level?)
- Both are in the transcripts (`"type":"api-request"` lines: `params.model`, `params.output_config.effort`; 92% of
  tasks record an effort) and in the mod's `turn.step` input. 0.2.5 logs them in each record.
- Effort moves the prior a lot: xhigh/max tasks pass 60 s 57% of the time (median of those 211 s), high 22%
  (115 s), low/medium 2%. Model can't be tested here: 150 of the 176 tasks over 60 s are Opus.
- So one shared range is off per effort level: it holds 85% for high effort (too wide) and 71% for xhigh/max.
- A separate history per effort level (or model) doesn't help: it thins out toward the 20-task floor and scores no
  better (-1% on the high end).
- One shared history with a time factor per effort level does (factor = the level's median / everyone's, tasks over
  60 s: high 0.69, xhigh/max 1.28). High effort then holds 74% at 3.4 min wide (was 85% at 4.9) and shows
  `ETA 1-3 min` at 1 min instead of `2-5`; xhigh/max holds 73%. The overall score moves only +1% (pinball loss on log
  time left): right for each setting, not sharper.
- Other signals, same test, all within 3% of 0.2.5: the previous task in the session (best, up to +2.5% on the high
  end, but it leaves the per-effort gap), project, slash command, and in flight, whether a subagent was spawned yet.
- Confidence: the per-effort gap (85% vs 71%) is solid on this history; the +1-3% scores are noise-level. One machine,
  57 high-effort and 106 xhigh/max tasks over 60 s.
- **Recommendation (not built):** if anything, the per-effort factor on the shared history, fitted on the mod's own
  records once enough carry effort. Present it as honest per setting, not as a sharper ETA. As in the 2026-11-24
  spike, signals known at prompt time move the estimate but don't narrow it; only progress (steps done / total,
  spike 2) can.

## Step countdown (2026-11-28): 0.2.7 counts down from the Task list

Turned off in 0.2.10 (2026-12-01): it held less than the band on both machines; see the last section.

Trigger: the user saw `ETA 3-4 min`, then the task was done, and the ETA never went down. Not a refresh bug: since
0.2.5 the text changes every 10-20 s, and the band climbs by design (above). Numbers: `experiments/steps_replay.py`
-> `experiments/results/steps_replay.txt`, main-thread tasks since 2026-11-25 (Task tools on): 115 tasks, 38 over
60 s, 12 of those with Task calls, 10 that finish a step. Only those are replayed; every other task shows the band
either way. Factors fit leave-one-task-out; "held" as above.

- **Rule (S2, shipped in 0.2.7):** `left x last / done - (elapsed - last)`, with `done` = steps finished in this task,
  `last` = active s at the latest one, `left` = steps to go. Range = that x 0.43 to x 0.82 (x 0.79 / 0.84 at the
  bold / cautious settings), floored at 30 s. The elapsed band shows instead with no step done in this task yet, none
  left, or once the countdown runs out (the whole remaining share, not one step's).
- Counts are per session, so a plan from an earlier prompt carries over, but only this task's steps set its pace.

| Rule (12 tasks with Task calls) | Held | False `<1 min` | Climbs per task | Ticks from steps |
|---|---|---|---|---|
| B: elapsed band only (0.2.5) | 80% | 0 | 5.5 | 0% |
| S1: countdown, floor at 0 | 76% | 1 | 4.3 | 37% |
| S2: countdown, band once it runs out | 76% | 1 | 4.6 | 35% |
| S3: flat between completions | 77% | 1 | 4.2 | 37% |

- The gain is modest. While steps show, the range almost never climbs (0.08 per task); the remaining climbs happen
  on the band or when it switches between the two. Steps cover about a third of the ticks of these tasks, and
  about a third of long tasks use the Task list at all.
- The one false `<1 min` (S1-S3 alike): a 962 s task with 1 step left at 200 s (estimate 64 s). That step took
  135 s, then 629 s of work came after the plan. Switching to the band whenever steps would say `<1 min` removes it,
  but held drops to 68% and climbs rise: not taken.
- All steps done -> task end (9 tasks): median 12 s, 75% 42 s, 90% 629 s. "All done" doesn't mean nearly finished,
  so it shows the band.
- `<1 min` reads off a high end under 90 s (minutes round), so the replay now counts false `<1 min` there; same counts.
- Thin: one added task moved the low factor 0.54 -> 0.43 between runs; the high end stayed 0.82. Reruns drift (the
  script reads live transcripts and drops the last task of a file written in the past 10 min). Refit when more
  records with steps exist; each record now logs `todos0` ([done, total] at the start) so `/eta feedback --history`
  records can be replayed without transcripts.

## Hit rate in `/eta` (2026-11-28, 0.2.8)

Why: before going public, the open question is whether the ~75% holds on other people's machines; one machine's
replays can't answer it. `/eta` now prints its own hit rate, and `/eta feedback` sends the same report, so each
feedback carries the sender's number.

- **Measure (`hitRate()` in `eta.ts`):** of the time a range was on screen, the share in which the task's time left
  was within the high end shown. It is the replays' "held", read off each record's `shown` log (the rounded text
  people saw), so it is comparable to the 76-80% above. `running · 7m` is no range and doesn't count.
- Records before 0.2.5 carry no `model`; `/eta` leaves them out. They ran the frozen range: on the author's machine
  they held 53% (14 tasks, 42 min on screen).
- **Author's machine, 0.2.5+ records:** held 89% over 18 tasks and 56 min on screen, against a 75% aim. That hints
  the band is too wide here (as the high-effort 85% above did), but 18 tasks is thin; read it again past ~50.

## Work PC: two clocks (2026-12-01, 0.2.9)

The work PC's 0.2.5+ records held **54%** (90 tasks, 264 min on screen): 98% on tasks ending by 6.5 min, 21% on
longer ones, which hold 57% of the on-screen time. The replays above said 76%, because they score the band in the
history's own units.

- **Cause:** the history sums `turn_duration`, and Claude Code leaves waits on the person out of it, permission
  prompts included (untimed Bash calls of 744-842 s, a `git commit` and a `cat >` held on approval, logged as
  42-77 s). The live clock paused only for questions, and 0.2.5's comment claimed the opposite. 29 of 91 tasks:
  `turn_duration` < 0.8x the live clock; none above 1.2x.
- **Second effect:** the history dropped tasks with a 10+ min gap or a question, waits `turn_duration` already
  leaves out, so it lost the long tasks: 12% of tasks over 60 s ran past 6.5 min, against 28% live.
- **Replay** of the band on the live tasks, history minus the task's own session, nothing fitted
  (`experiments/work_pc/`): as shipped 55% (live: 54%); clock without permission waits 66%; plus history keeping
  tasks that have `turn_duration` 76%.
- **0.2.9:** the clock pauses while `session.state` is `waiting` (permission prompt, dialog), counted once with a
  question; `taskDurations` keeps any task with `turn_duration` and filters only the wall-clock fallback. Records
  carry `v: 2`; `/eta`'s hit rate counts only those.
- Step factors refit on the work PC: high 1.64 vs shipped 0.82, S2 59% vs band 64% on 22 tasks. `greg audit` keeps
  the old filter (post 1's numbers).

## Author's machine and the step countdown (2026-12-01, 0.2.10)

Same scripts on the author's machine:
- **Live records (old clock):** held 77% over 42 tasks, 151 min on screen (the 89% above was 18 tasks): 100% on
  tasks ending by 6.5 min, 66% past it. The work PC's pattern, milder.
- **Two clocks:** permission waits are rare here (auto mode): 3 of 44 tasks have `turn_duration` < 0.8x the live
  clock, so the clock fix changes little.
- **Band replay (sim2):** history as before 80%; 0.2.9's history 89% (670 tasks; 28% of tasks over 60 s run past
  6.5 min vs 23% live). 0.2.9 brings the work PC to its aim (76%) and makes this machine cautious (89%): too wide,
  the safe way to miss. Per-user scale, not a fix to ship blind.
- **Step countdown, shipped factors** (`steps_replay.py` with 0.82 / 0.43 fixed): S2 held 67% vs the band's 75% on
  21 Task-list tasks, and showed `ETA <1 min` with 2+ min left on 5 tasks (band: 0). Refit leave-one-out (2.30 /
  0.79) reaches 74% but still 4 such tasks. Worse than the band on both machines.
- **0.2.10:** the step countdown is off; the band alone shows. Steps are still logged (`todos`, `todos0`) for a refit
  once other people's records arrive. 0.2.11 removes the `nudge` option: it only fed that refit, at a cost
  in tokens to whoever turned it on. Task lists still log steps, but the third of tasks with a list was
  measured with the nudge on; without it (and without `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`) expect few or none.

## Ask the agent instead of history? (2026-12-05)

User question: why not ask the agent "what is the ETA for this"? Simpler than history, maybe more accurate.
`experiments/agent_eta.py` (frozen output `experiments/results/agent_eta.txt`, Haiku in `agent_eta_haiku.txt`)
sent each of the 602 tasks the mod loads to Opus 5.5 (`claude -p`, effort medium, no tools; prompt, previous
prompt, project, model, effort) for the median and the 75% / 90% times. $7.78 at list price, about 3 s a call;
Haiku 5.5 $0.32.
- **Up front it has signal:** rank correlation 0.68 with the real time, but it guesses 2.4x too long (the
  overshoot in arXiv 2604.00010). Raw, it holds 85% / 91% at 6.2x too wide, pinball +3% over history alone.
  As a filter on history (the band over the 100 tasks with the closest guess) it holds 75% / 90%, 5.1x too wide
  vs 7.8x, pinball +26%. The signal is mostly "trivial or not": over 60 s the correlation drops to 0.36.
- **In flight it adds nothing:** greg-eta shows nothing before 60 s, and by then the task is known not to be
  trivial. On tasks over 60 s, the agent's own range held 70% vs the band's 76%, pinball -82% low / -23% high,
  `ETA <1 min` with 2+ min left on 13% of tasks (band: 0). The band of 100 similar guesses: -0.7% / -0.7%, the
  band again. Rescaling history by the guess: held 93% but 11.1 min wide.
- **Verdict:** keep the band. Asking pays only for an ETA before the first minute, which greg-eta doesn't show,
  and even there it needs history to fix its bias. Limits: one machine; a replay has no repo or earlier
  conversation (the live agent might do somewhat better); one answer per task; higher effort untested.

**First minute, trivial or not (Part 3, user's idea: a cheap model flags the long ones early).** 29% of tasks run
past 60 s. Logistic regressions, 10-fold cross-validated; a flagged task (P >= 50%) shows the band over the other
flagged tasks from 10 s. AUC (0.5 = coin) for "runs past 60 s":
- Free signals: effort 0.71 (low/medium tasks pass 60 s 2 of 106 times), previous task 0.62, prompt length 0.51;
  all three 0.76 (flags 20% of tasks, 59% of them run long, catches 42% of long tasks).
- Opus guess 0.79; with effort and previous task 0.82 (flags 22%, 69% run long, catches 51%). Haiku 0.67; with
  effort and previous task 0.79.
- The early range holds 75-77% whichever signal flags, about 3 min wide (`ETA 2-5 min` at 10 s): the band over
  flagged tasks keeps it honest. The signal decides only how many long tasks get it early.
- Effort works here because the author switches levels. Within one level, free signals score 0.52-0.62, the Opus
  guess 0.74-0.79, Haiku 0.64-0.68. For a user who never changes effort, only Opus adds much, at a model call
  per prompt.
- **Verdict:** Haiku isn't worth a call (close to prompt length within an effort level). If anything ships, it's
  the free signals in the shared `status()` after Wave 4; Opus only if a ~$0.01, ~3 s call per prompt is
  acceptable. Sonnet untested. Gain at best: the ETA ~50 s earlier on about half the long tasks.

## Ask the agent mid-task, after it has read the code? (2026-12-13): no

The 2026-12-05 test asked a separate Opus that saw only the prompt. `experiments/inflight_eta.py` replays the gap:
the transcript up to a checkpoint (the agent's text, stored thinking, tool calls and results; 4K characters a
result, 200K in all) goes to Opus 5.5 (medium, no tools) as its own work so far, for the time left (median, 75%,
90%). Same 175 tasks over 60 s; skill = pinball on log(time left) at the median and 75% against the 0.4.4 band at
the checkpoint, 90% interval from resampling tasks; continue only at +10% or more with the low end above 0. The rule
was fixed before each stage.
- **Pilot, 40 tasks at 60 s, 2, 4 and 8 min** (`results/inflight_eta_pilot.txt`, $7.71): its own range -12%
  (-48% to +17%); corrected for its lean (it guesses about 2x too long) -9%. From 2 min on it is clearly worse:
  -46% (-100% to -5%). At 60 s alone +10% / +17%, but found after looking.
- **Stage 2, 60 s only, the other 135 tasks, correction fixed from the pilot** (`results/inflight_eta_at60.txt`,
  $7.37): own range -8.8% (-28.9% to +9.9%), corrected -3.8% (-25.6% to +16.4%). The pilot's 60 s gain did not
  hold. `ETA <1 min` with 2+ min left: 10% / 19% of tasks (band 0%).
- It does rank tasks better than the prompt-only guess (at 60 s, 0.53 vs 0.33 on the 135), but not well enough to
  beat the band, which knows how long the past tasks still running at that point took.
- **Verdict:** abandon. The data rule out a +10% gain for its own range, and allow at most +16% for the corrected
  one, at a model call per task over 60 s. Limits: a replay, not the live agent (most thinking blocks are stored
  without text; no CLAUDE.md or earlier turns); one machine; Opus at medium effort.

**Second session (2026-12-13): can greg-eta ask by itself, with a cheap automatic call? No, as things stand.**
Rules in `docs/superpowers/specs/2026-12-13-inflight-agent-eta-pilot-design.md`, fixed before each stage.
- **Pilot at 80 tasks** (`results/inflight_eta_pilot80.txt`, 169 answers, $15.93 in all): own range -3.3% (-26.6%
  to +16.0%), corrected -0.5% (-25.8% to +21.1%). Still unclear at 80: abandon, by the rule.
- **Stage 3, the band nudged by the agent** (`results/inflight_eta_nudge.txt`, cached answers, no new call): the
  band's median time left moved by b x log(agent / band), b fit leaving the scored task out (0.44); its spread
  refit the same way. 264 answers: **+8.0% (+0.3% to +14.6%)**; the same refit without the agent -0.4%. Real but
  under +10%: abandon. On the live display it holds about as often as the band (77% vs 76%), 0.4 min wider, and
  shows a false `ETA <1 min` on 6% of tasks (band 0%).
- **Stage 4, a fork of the real session** (`results/inflight_eta_fork.txt`, $18.79 for 62 answers, about $22 with
  the spike and re-asks): `claude -p --resume --fork-session` on a copy of the session cut at the checkpoint, from
  the task's prompt, real model and effort, the agent's thinking by signature, CLAUDE.md, hooks off, no tool run,
  the copy deleted after the call. A tool still running at the checkpoint gets a stand-in result. 39 Opus 5.5
  tasks of the pilot 40, 60 s and 2 min: own range -10.4% (-37.1% to +11.2%), nudged +3.9% (-24.3% to +24.3%),
  fork against the replay -2.4%. UNCLEAR; the rule's next 40 tasks (~$18, past the $25 agreed) were not run: the user chose to stop and abandon.
- **Across checkpoints it splits** (found after looking, not deciding): at 60 s the nudge helps in both the replay
  (175 tasks, +9.9%, +1.1% to +17.8%) and the fork (39 tasks, +20.5%, -2.1% to +35.2%); at 2 min it hurts
  (replay -6.0%, fork -41.9%). The agent gets more confident just as it gets wrong.
- **What users would see** with one ask at 60 s, on the live band: replay 81% held vs the band's 76%, but 5.3 min
  wide vs 3.6, and a false `ETA <1 min` on 5% of tasks; the same refit without the agent holds 78% at 4.7 min and
  0%. Most of the held gain is the wider band, not the agent. Fork: 85% vs 88%, 4.9 vs 3.6 min, 3% false.
- **Cost per ask:** side call (replay) about $0.05-0.08 on Opus; task-only fork about $0.30 (first ask $0.56, a
  second ask of the same task reads its cache); a whole-session fork $0.44 cold, $0.02 warm. A product would be
  cheap only if its fork reads the running agent's own cache, which is not verified. Each ask also spends the
  user's usage limit (this run hit the 5-hour limit once).
- **Verdict:** the agent knows something at 60 s that the band does not, but too little to pay for itself: on the
  display it buys a wider band and the false `ETA <1 min` that the band never shows. Worth reopening only as a
  one-ask-at-60-s design that can widen the band and never narrow it, tested on fresh tasks.
- **Widen-only, one ask at 60 s** (designed after the results, cached answers, not deciding): band's low end kept,
  high end = max(band, nudged). Replay, 175 tasks: 88% held, 6.1 min wide, 0% false `<1 min`; the plain band needs
  ~8.4 min for 88% (top end at 80%: 81%, 5.1 min; 85%: 86%, 7.0 min; 90%: 91%, 10.4 min), so ~2 min narrower at the
  same held. Fork, 39 tasks: 94% at 5.4 min vs the band's ~92.5% at that width, a small edge. Only a gain for a
  higher-held setting; at the 75% default it can only widen. Confirming needs fresh tasks with the fit frozen: 63
  over 60 s since 2026-12-05 (~$4 of side calls), likely too few to settle a ~4-point edge.
  **Frozen as stage 5** (spec, 2026-12-13): `STAGE=fresh60` waits for the first 210 tasks over 60 s after the
  2026-12-05 set (about early January 2027, ~$12), then scores once: PASS (low end above 0) = opt-in cautious
  mode, else drop for good. `REHEARSE=1` on the old 175 reproduces +4.1% (+0.9% to +7.7%).
  **Moved to the work laptop** (spec "Stage 5 amendment", 2026-12-13, before any work answer): its own history,
  which no fit or stage has seen, is ready now. `HOST=work STAGE=fresh60` there: newest files until 600+ tasks and
  210+ over 60 s (band leave-one-out), test = first 210 over 60 s by seed-13 shuffle, counts only until `GO=1`.
  Only the printed numbers come back; no work transcript leaves that machine. That run is the one look: PASS =
  build the opt-in mode, and the desktop January run becomes its pre-release check; DROP = drop for good, no
  desktop retry. Desktop transcripts are now kept 365 days (`cleanupPeriodDays`), so the 602 set survives.
  **Result (work laptop, 2026-12-14): DROP for good.** 210 work tasks over 60 s: widen-only 86.9% held at 4.4 min
  vs the band widened to the same width 86.7% at 4.3 min, edge +0.2% (-1.4% to +1.9%), 0% false `<1 min`, $12.44.
  No opt-in mode, no desktop January run. Full table: "In flight, ask the agent at 60 s (2026-12-14)" below.

## Why the band never says the end is near (2026-12-13): by design, keep it

**Question (the user):** when a task finishes, the screen almost always still shows a range of a few minutes.
Should the band take a risk on a smaller number, right less often but able to say "almost done"?
**Answer: no.** The band knows only how long the task has run. Share of the tasks still running at t that end
within the next 60 s (the 601 newest tasks `experiments/band_replay.py` loads, author's Claude Code, desktop):

| Still running at | 1 min | 2 min | 3 min | 4 min | 6 min | 8 min |
|---|---|---|---|---|---|---|
| Ends in the next 60 s | 37% | 33% | 24% | 12% | 11% | 8% |
| Median time left | 1.6 min | 2.2 min | 2.7 min | 3.0 min | 3.8 min | 3.6 min |

- The chance never passes 37% and falls as the task runs, while the time left grows (the long tail). The moment a
  task ends looks the same as a moment with minutes left, so no choice of quantile can say "almost done".
- A risky `ETA <1 min` would be wrong 63% of the time at best, about 90% after 4 min. Tried twice and dropped:
  the step countdown (0.2.7-0.2.9) and the in-flight agent ETA (section above), both showed false `<1 min`.
- A lower number is not a bet that sometimes pays off: with the same information, the true quantile has the lowest
  pinball loss, and any other number adds error.
- The band already takes the 50/50 risk: its low end is the median (`LOW_P = 0.5`), so half the tasks end before
  it, and a task that ends while the screen says `2-4 min` is expected. `held` (76%) checks only the high end, so
  compare designs on pinball loss too (the replays above do), not on held alone.
- **Wording:** `ETA ~2 min (≤4)` was proposed to show that the low end is a 50/50; the user found it hard to read.
  Keep `ETA 2-4 min`; the README FAQ explains the low end.
- **Reopen only** with a signal that tells "about to end" from "mid-work", replayed against the band. Lowering the
  numbers is not an option.

## First minute with free signals, in all three agents (2026-12-06): no-go

Question: should greg-eta show a range before 60 s for tasks that free signals (effort, prompt length, previous
task) flag as long? No model calls. `experiments/first_minute_flag.py` -> `experiments/results/first_minute_flag.txt`
(Claude Code and Codex); the per-effort scale on Codex: `experiments/band_replay.py --codex` ->
`experiments/results/band_replay_codex.txt`. opencode not tested: 220 prompts here.
- **The signals exist in all three agents.** Effort: Claude Code `api-request` lines (93% of tasks), Codex
  `turn_context.effort` (100%), opencode `model.variant` on the user message (86% of prompts). Prompt length: all
  three (Codex: the first user `response_item`; the `user_message` event is missing on about 2/3 of tasks).
  Previous task: from each history.
- **The user would see the same number 50 s sooner.** At 10 s a flagged task shows `ETA 2-5 min`. At 60 s the band
  shows `ETA 2-5 min` (Claude Code) or `2-6 min` (Codex). Nothing changes after 60 s: the ETA shows earlier, it is
  not more precise. It reaches 45-57% of the tasks over 60 s in Claude Code, 73-80% in Codex. No high end goes up at
  the 60 s handover.
- **It adds misses where the bare ⏳ has none.** Over every early tick it holds 75%, on target: calibrated for what
  is known when it shows. Its misses all land on the tasks that turn out long: there it held 66-70%. (Not comparable
  with the band's 76% past 60 s, which conditions only on what is known at display time.) And 11-16% of the tasks
  under 60 s in Claude Code (33-39% in Codex) would show `ETA 2-5 min`, then finish inside the minute: the up-front
  overestimate the README says nothing fixes.
- **For a user on one effort level, the flag is all or nothing.** Within one level, prompt length and previous task
  score AUC 0.56-0.62 in both agents (0.5 = coin). Claude Code at high (25% of tasks past 60 s): never flagged,
  nothing changes. At xhigh/max (56%), or Codex xhigh/max (67%): every task flagged, the short ones too.
- **Effort's other use does not replicate.** The per-effort time scale (2026-11-27, Claude Code: high held 85% ->
  74%) does nothing on Codex: factors 0.91 / 1.09, high held 63% -> 64%, pinball -0.5% / -0.9%. Codex high-effort
  tasks hold 63% under every variant tested (49 tasks over 60 s: thin).
- Side finding: `mod/codex/rollout.ts` counts the tasks in subagent rollouts (181 here, most end in seconds).
  A throwaway replay gave the same band past 60 s with or without them (held 76%, 5.2 min wide): they end before
  60 s and only take places in the 600-task window. opencode (child sessions) and Claude Code (sidechains) already
  leave theirs out.
- **Verdict: no-go.** Keep the bare ⏳ before 60 s. The early range trades a 50 s head start for more misses on the
  long tasks it is for, and a user who never changes effort gets nothing or a range on every prompt (that most users
  keep one level is my judgment, not measured). The per-effort scale stays unbuilt. Limits: one person's history on
  two agents.
- **Follow-up (user leans go, target ~70% on long tasks):** `experiments/first_minute_level.py` ->
  `experiments/results/first_minute_level.txt`. Flag by effort level alone (most of the user's tasks at that level
  run past 60 s): only xhigh/max is flagged, in both agents. Long tasks hold ~70% with the early high end at the 80th
  percentile (Claude Code) or 75th (Codex), text nearly unchanged (`ETA 1-5 min` at 10 s, `2-5 min` at 60 s). The
  problem left is the short tasks: per 100 prompts, 11 (Claude Code) / 15 (Codex) show a number and end inside the
  minute, and the first high end shown is 14-21x the time really left. A word with no number ("likely 1+ min") is
  right on 61% / 72% of the tasks that show it, 74% / 83% of the time it is on screen, and can be wrong by under a
  minute only. **Built in greg-eta 0.4.0 (user's call 2026-12-06): the words, no number.** Before 60 s a task at a
  flagged effort shows `⏳ likely 1+ min`, the rest a bare `⏳`; from 60 s the range is unchanged. A number was turned
  down for anchoring: `ETA <5 min` on a task that ends in 40 s reads as a range so wide it never misses. Smoke on the
  shipped loaders: xhigh and max flag on Claude Code (600 tasks) and Codex (394, subagent rollouts now left out as the
  replay did); nothing flags on opencode (max has 12 tasks, high 41% past 60 s). In Claude Code the words wait for the
  task's first model request, which carries its effort.

## In flight, ask the agent at 60 s (2026-12-14): dropped

Question: the 2026-12-05 replay gave the agent only its prompt. With its own work so far in view, does the agent
know its time left better than the band? `experiments/inflight_eta.py` sends what the agent had done by 60 s (its
tool calls, results and text, oldest first, long output cut) to Opus 5.5 (`claude -p`, effort medium, no tools, no
hooks or plugins, no session saved) and asks for the median and the 75% / 90% time left. The method was fixed on the
author's machine (175 replay tasks: the fit b = 0.49, q75 = 0.59), then frozen on 2026-12-13 for one look on new
tasks: `HOST=work STAGE=fresh60` on the work PC, 210 tasks over 60 s (seed 13), started 2026-12-01 to 2026-12-11,
history = that machine's newest 604 tasks, leave-one-out. Output: `experiments/results/inflight_eta_stage5_work.txt`.
- **Widen-only:** the high end can only go up, to `t + band median left x exp(b z + q75)` (z = log of the agent's
  median over the band's median left), never down. It is scored against the band with its top end raised until
  the median width is the same, so the agent has to beat plain widening.
- **Rule (frozen before the run):** pass if the 90% bootstrap interval of the edge in held is above 0 and there are no
  more false `ETA <1 min` than with the band.

| At 60 s, 210 tasks, every 10 s tick | held | median width | false `<1 min` |
|---|---|---|---|
| band 0.4.4 (top end 75%) | 78.0% | 2.1 min | 0% |
| band, top end 84% (same width) | 86.7% | 4.3 min | 0% |
| widen-only, one ask at 60 s | 86.9% | 4.4 min | 0% |

- **Edge at the same width: +0.2%** (90% interval -1.4% to +1.9%). All 210 answered, $12.44 at list price.
- **Verdict: dropped for good**, no retry. The agent's view of its own work adds nothing that a wider band doesn't.
  The 84% band does not ship either: it is the same width-for-held trade the `optimism` setting already offers
  (cautious = 80%), and it doubles the width for +8.7 points. Limits: one person's work PC over 10 days; a replay
  without CLAUDE.md, the hidden reasoning or earlier turns beyond the previous prompt (a live agent might know more);
  Opus at medium effort only.

## Sources (papers and claude-eta opened and checked 2026-11-24)

- [arXiv 2604.22750](https://arxiv.org/abs/2604.22750): re-runs of one SWE-bench task, priciest ~2x the cheapest
  typically, up to 30x at the extreme; agent self-prediction correlates up to 0.39 and underestimates.
- [TokenCast, arXiv 2609.35760](https://arxiv.org/abs/2609.35760): 90% interval covers 82.0% at task start,
  89.8-92.8% in flight.
- [BAGEN, arXiv 2606.00198](https://arxiv.org/abs/2606.00198): agents' own intervals cover at most 47%; stopping
  early saves 28-64% tokens on failed runs.
- [arXiv 2604.00010](https://arxiv.org/abs/2604.00010): pre-task time estimates overshoot 4-7x (5-10x agentic).
- [Scout, arXiv 2611.09028](https://arxiv.org/abs/2611.09028): output length "depends mostly on the problem".
- [arXiv 2511.00197](https://arxiv.org/abs/2511.00197): failed trajectories are longer and more variable.
- [arXiv 2611.21614](https://arxiv.org/abs/2611.21614): 5,835 runs, placebo-controlled; enforcing a token cap cut
  resolution by 20.0 points; disclosing the budget never helped beyond placebo.
- [On the Clock, arXiv 2610.10833](https://arxiv.org/abs/2610.10833): harness-fed time plus enforcement worked
  without performance loss (small Qwen models only).
- [AgentTime, arXiv 2610.09944](https://arxiv.org/abs/2610.09944): forecasts overestimate natural runtimes.
- claude-eta (GitHub README): publishes median error 70-95% and 80%-interval coverage of 75-80%.
- Mechanism prior art (no published eval; from the earlier reviewer research, not re-checked here): Redline (`/redline 10m $5`), brewtools agent-deadline, Agent SDK
  `maxTurns` / `maxBudgetUsd`.
