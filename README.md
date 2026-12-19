<p align="center">
  <img src="docs/post/img/band.svg" width="720" alt="A coding agent at work in the terminal, 1 minute 40 seconds in. Above the prompt, greg-eta shows: ETA 3-4 min.">
</p>

<h1 align="center">Deadline Greg</h1>

<p align="center">
  <em>Greg keeps asking if it's done yet. Now you can tell him.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20opencode%20%7C%20Codex-111111?style=flat-square" alt="Works with Claude Code, opencode and Codex">
  <img src="https://img.shields.io/badge/your%20logs-stay%20on%20your%20machine-111111?style=flat-square" alt="Your logs stay on your machine">
  <img src="https://img.shields.io/badge/license-PolyForm%20NC-111111?style=flat-square" alt="PolyForm Noncommercial license">
</p>

<p align="center">
  <strong>A live ETA for your coding agent, in Claude Code, Codex and opencode.</strong><br>
  <sub>Aims to hold 3 times in 4: held 76% live over 150 tasks. Calibrated on one developer so far.
  <a href="docs/post/i-timed-1000-agent-tasks.md">Writeup</a> &middot; <a href="experiments/">reproduce it</a>
  &middot; <a href="#time-your-own-agent">run it on your logs</a>.</sub>
</p>

Try it in Claude Code (other agents: [Install](#install)):

```
/plugin marketplace add stavrosmachinima/deadline-greg
```
```
/plugin install greg-eta@greg
```

---

<p align="center">
  <img src="assets/greg.svg" width="360" alt="Greg, tapping his watch: 3pm sharp. 15 minutes, you hear me? Is it done yet?">
</p>

Every company has a Greg.

> "Is it done yet?"

Your agent can't answer him. Ask it up front and it says "a few minutes". I timed 1,003 tasks to check: nothing
in the prompt gets an honest ETA below 12x the real time. Once the task is running, it gets answerable.

Deadline Greg is two plugins, one for each thing Greg says:

| | **greg-eta** | **deadline-greg** |
|---|---|---|
| Greg says | "Is it done yet?" | "You have 10 minutes." |
| What it does | Shows the time left while the agent works | Gives the agent a deadline it sees and can't run past |
| You type | Nothing. `/eta` shows how often it held | `/greg 10m <task>`, or "you have 10 minutes" |
| Status | Calibrated: held 76% against a 75% aim | Experiment: not measured yet |

Install one or both.

## Numbers

<p align="center">
  <img src="docs/post/img/vs.svg" width="760" alt="Replayed on the same 175 Claude Code tasks that ran past a minute. The time-left range held: a countdown 49%, asking the agent 70%, greg-eta 76%, against a 75% aim. Said under a minute with 2 or more minutes left: countdown 20% of tasks, the agent 13%, greg-eta 0%.">
</p>

**On other machines and agents.** The chart scores all three the same way, on one task set from my machine. Replayed
with the plugin's own history filter instead, greg-eta held 76% on my work PC and 89% on my own machine, against a
75% aim. 89% means too wide there, the safe way to miss. Replayed the same way on my
opencode history (191 tasks, 74 past the first minute) and my Codex history (394 tasks, 211 past it), it held 76% on
both. Live on my work PC, over 150 real tasks, it held 76%. Asking the agent again at
60 s, with its work so far in view, held no more than the band widened to the same width (210 work-PC tasks). Small samples, one person. Most tasks end inside the first minute, so before then it shows no number: a bare
`⏳`, or `⏳ likely 1+ min` at an effort level where most of your past tasks ran longer. Method, tables and limits: [the writeup](docs/post/i-timed-1000-agent-tasks.md) and
[the ETA findings](docs/research/2026-11-24-eta-findings.md).

## greg-eta: the time left

Past the first minute, greg-eta shows how long the running task still needs: in Claude Code in the band above the
prompt, in opencode right of the prompt, in Codex in the status line. Before that, a bare `⏳` says it is timing.
At an effort level where at least half of your past tasks (20 or more) ran past a minute, such as xhigh for me, it
says `⏳ likely 1+ min` instead: replayed, right on 61% (Claude Code) and 72% (Codex) of the tasks that showed it.
Words, not a number: a first-minute range told the quick tasks 11-27 times their real time left. It
reads your own past tasks from the agent's own logs, on your machine. When a task runs long, the range goes up, not
down: with long-tailed task lengths that is the honest answer. It moves steadily, not 2-4, 2-5, 2-4: each end is
averaged over the two minutes either side of the time so far. The `optimism` setting picks how often the high end should
hold: cautious 80%, balanced 75% (default), bold 70%. `/eta` shows how often it held for you. The setting and
`/eta` are Claude Code only for now; opencode and Codex use balanced.

## deadline-greg: the deadline (`/greg`)

```
> /greg 10m add rate limiting to the upload endpoint
  ...
  Greg: 8m 40s, on time. Was it done? /greg yes | partly | no
```

`/greg 10m <task>` gives your agent a deadline. Or just say it in the prompt: "you have 10 minutes", "within 1h",
"15-minute deadline". The agent plans, guesses its own size (`Greg estimate: N tool calls`), sees the time left
after each batch of tool calls, and can't call tools after zero. It ends with Done / Not done / What's left.
`/greg stats` shows how your deadlines went.

This one is an experiment. A deadline can make an agent cut corners: a [placebo-controlled study](https://arxiv.org/abs/2611.21614)
found that enforcing a token budget cut solved tasks by 20 points. Whether `/greg` lands tasks on time *and* done
is not measured yet. Your `/greg yes | partly | no` answers are that measurement.

## Why not an ETA up front?

<p align="center">
  <img src="docs/post/img/time-left.svg" width="760" alt="Minutes a task still needs, by minutes it has already run. The 1-in-10 line climbs from 6.8 to 26.7 minutes; the typical line from 43 seconds to 4.9 minutes; a countdown from the 90% ETA reaches zero at 7.4 minutes.">
</p>

**Up front.** A 90% upper bound, quoted before each task, fit on my first 70% of tasks and tested on the latest 301:

| how the ETA was made | held | bound / real time |
|---|--:|--:|
| one number for every task | 94% | 15.0x |
| keywords in the prompt | 95% | 17.3x |
| prompt length | 93% | 14.5x |
| which project | 94% | 14.6x |
| the 30 most similar past prompts | 96% | 14.3x |
| a local 8B model guessing the steps | 94% | 14.7x |
| **the smaller of the last two** | **93%** | **12.0x** |

Every method stayed honest. None got close to a number you could plan with. A task is long because it takes many
steps (8x spread), not slow ones (2x), and nothing in the prompt says how many.

## Time your own agent

```bash
uvx --from "git+https://github.com/stavrosmachinima/deadline-greg#subdirectory=greg" greg audit
```

<p align="center">
  <img src="docs/post/img/card.svg" width="640" alt="greg audit card: 1,003 tasks in 34 projects, typical 43 s, 1 in 10 over 6.8 min, an honest 90% ETA held 94% of the time and was 15.0x the real time.">
</p>

Reads your Claude Code logs on your machine. No keys, no network. It prints numbers, never your prompts. It only
sees the transcripts Claude Code still keeps (old ones go after `cleanupPeriodDays`). `greg audit --share` prints an
anonymous summary: [paste it in Discussions](https://github.com/stavrosmachinima/deadline-greg/discussions). At 25
shared cards I'll publish the combined numbers. Needs [uv](https://docs.astral.sh/uv/) and Python 3.10+.

## Install

**Claude Code**, as three separate prompts:

```
/plugin marketplace add stavrosmachinima/deadline-greg
```
```
/plugin install greg-eta@greg
```
```
/plugin install deadline-greg@greg
```

greg-eta is the ETA, deadline-greg is `/greg`. Install one or both. Restart Claude Code after. `/greg` needs `python3` (3.9 or later).

**opencode** (tested on 1.14). Clone the repo:

```bash
git clone https://github.com/stavrosmachinima/deadline-greg ~/deadline-greg
```

For greg-eta, add its full path to the `plugin` list in `~/.config/opencode/tui.json`:

```json
{ "plugin": ["/home/you/deadline-greg/mod/opencode/eta.tsx"] }
```

For `/greg`, add the adapter's full path to the `plugin` list in `~/.config/opencode/opencode.json`:

```json
{ "plugin": ["/home/you/deadline-greg/plugin/opencode/greg.js"] }
```

Restart opencode. greg-eta needs nothing else: opencode runs it. `/greg` works as in Claude Code, and needs
`python3`; Greg's own answers (stats, the stop line) show as a toast.

**Codex** (tested on 0.174). Install one or both:

```bash
codex plugin marketplace add stavrosmachinima/deadline-greg
codex plugin add greg-eta@greg
codex plugin add deadline-greg@greg
```

greg-eta needs Node 22.18 or later and Codex's custom status line, which is experimental: turn on "Custom status
line" in `/experimental`, restart Codex, then pick greg-eta in `/statusline` > Choose a status line provider.

`/greg` needs `python3`. Codex runs a plugin's hooks only after you trust them: open `/hooks` in Codex and trust
deadline-greg's, after the install and again after each update. In Codex the command is `$deadline-greg:greg`, as in
`$deadline-greg:greg 10m <task>` or `$deadline-greg:greg stats`. A deadline in plain English works as in Claude Code.

Both plugins are a beta, calibrated on one person. If you try them, `/eta feedback --history <text>` and
`/greg feedback <text>` send me your numbers, never your prompts. That is the only way to learn whether it holds for
anyone else. opencode and Codex have no `/eta` yet: tell me how the ETA did for you in
[Discussions](https://github.com/stavrosmachinima/deadline-greg/discussions).

## Commands

| Command | What it does |
|---------|--------------|
| `/eta` | How often the ETA held for you, your history size, and the last tasks, predicted vs actual. |
| `/eta feedback [--history] <text>` | Send me a note. `--history` adds your task records: durations and what the band showed, no prompts. |
| `/greg <time> <task>` | Run a task under a deadline. Time is one number and a unit: `90s`, `10m`, `1h` (10 s to 8 h). |
| `/greg yes \| partly \| no` | Was the last `/greg` task done? Goes in your local log. |
| `/greg stats` | How your deadlines went: share on time, your done answers, how late the late ones were, tool calls vs the agent's estimate. |
| `/greg feedback [--history] <text>` | Send me a note, with your `/greg` log if you add `--history`. |

In Claude Code, `/greg yes | partly | no`, `stats` and `feedback` show as "UserPromptSubmit operation blocked by hook".
That is expected: Greg answers them himself, so the prompt never goes to the model and costs no tokens.

## FAQ

**Can it tell me when my agent will finish?**
Before it starts, no. Neither can your agent: [1,003 tasks say so](docs/post/i-timed-1000-agent-tasks.md). Once it
is running, roughly: greg-eta aims for 3 times in 4.

**Why does the range go up while I wait?**
Because a task that has run 10 minutes is more likely to be a long one. A countdown that ignores that is wrong
exactly when you care. An earlier version froze the first range; it held 48% of the time.

**Why does it still say a few minutes when the task finishes?**
The low end of the range is the typical case: half of tasks finish before it. Nothing warns that the end is a minute
away: of my tasks still running at 2 minutes, a third ended in the next minute; at 4 minutes, 1 in 8. A smaller
number would be wrong most of the time, so greg-eta says `ETA <1 min` only when that holds 3 times in 4.

**Does anything leave my machine?**
Only what you send with `/eta feedback` or `/greg feedback`: your note and numbers, never prompts, files or project
names. The `/greg` log names projects by a keyed hash. `greg audit` is under 300 lines of stdlib Python in
[greg/](greg/). Read them before 3pm.

**Only Claude Code?**
No. greg-eta runs in Claude Code, opencode and Codex, each from its own history. `/greg` runs in all three too.
See [Install](#install).

**Why "Greg"?**
Every company has one.

## Development

```bash
uv run --no-project --with pytest pytest plugin/tests -q   # /greg
cd greg && uv run --with pytest pytest -q                  # greg audit
cd mod && claude plugin test .                             # greg-eta
node --test mod/opencode/*.nodetest.ts mod/codex/*.nodetest.ts  # greg-eta in opencode and Codex
node --test plugin/opencode/greg.test.js                   # /greg in opencode
```

<details>
<summary><strong>Layout</strong></summary>

| Path | What it is |
|---|---|
| [mod/](mod/) | greg-eta: a Claude Code mod. The range is in [mod/hooks/eta.ts](mod/hooks/eta.ts), pure functions. [mod/opencode/](mod/opencode/) (a TUI plugin) and [mod/codex/](mod/codex/) (a status line provider) show the same range |
| [plugin/](plugin/) | deadline-greg (`/greg`): one stdlib Python hook script and one skill. [plugin/opencode/](plugin/opencode/) maps opencode's hooks onto the same script |
| [greg/](greg/) | `greg audit`: stdlib only, no network |
| [experiments/](experiments/) | The timing study and the ETA replays behind the numbers above |
| [docs/](docs/) | The writeup and the ETA findings |

</details>

## License

Source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE): free for noncommercial use; commercial use needs written permission. Contributions need a signed [CLA](CLA.md).

Text and data mining rights, including for training AI models, are reserved under Article 4(3) of Directive (EU) 2019/790. Commercial AI training needs written permission.
