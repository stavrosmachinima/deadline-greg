<p align="center">
  <img src="assets/greg.svg" width="480" alt="Greg, tapping his watch: 3pm sharp. 15 minutes, you hear me? Is it done yet?">
</p>

<h1 align="center">Deadline Greg</h1>

<p align="center">
  <em>Greg wants it by 3pm sharp. Greg gets it by 2:58.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-111111?style=flat-square" alt="MIT license">
  <img src="https://img.shields.io/badge/greg%20audit-no%20keys%20%C2%B7%20no%20network-111111?style=flat-square" alt="greg audit: no keys, no network">
  <img src="https://img.shields.io/badge/agents-Claude%20%C2%B7%20Gemini-111111?style=flat-square" alt="Claude and Gemini">
  <img src="https://img.shields.io/badge/built%20at-Gen%20AI%20Summit%20Athens-111111?style=flat-square" alt="Built at Gen AI Summit Athens">
</p>

<p align="center">
  <strong>1,003 agent tasks timed &middot; an honest ETA held 94% of the time &middot; and was 15x the real time</strong><br>
  <sub>Six weeks of one developer's Claude Code logs, 34 projects. A 90% ETA fit on the first 70% of tasks and tested on the latest 301. Keywords, prompt length, project, similar past prompts, a local 8B model guessing the steps: nothing got it below 12x. <a href="docs/post/i-timed-1000-agent-tasks.md">Full writeup</a> &middot; <a href="experiments/">reproduce it</a> &middot; <a href="#time-your-own-agent">run it on your logs</a>.</sub>
</p>

---

Every company has a Greg.

> "I want this done by 3pm sharp."

Greg doesn't care how long it takes. Greg cares when it lands.

Your AI agent can't tell Greg when it'll finish. I timed 1,003 tasks to check. So Deadline Greg doesn't ask the
agent when. It tells it.

## Before / after

You ask a research agent for a brief before a 3pm meeting. It says "a few minutes". At 2:59 it is still searching.

With Greg, you give it the time. If the time is too short, it says so before the clock starts:

```console
$ uv run python -m app.cli "COPD inhaler adherence in older patients: latest evidence and guideline changes, for a pulmonologist meeting" --minutes 1
SIMULATED plan: 8 questions, needs standard (Guideline details and study findings need a follow-up round and double-sourced facts.)
quote: minimum 120s, recommended 190s, you have 58s -> NOT FEASIBLE  (cap 8)
Refused up front; clock not spent. Ask for at least the minimum, or pass --best-effort.
```

Now you can push back on Greg with numbers. Give it 3 minutes and you get a sourced one-page brief before zero.
Exit code 0 on time, 1 late, 2 refused.

## Numbers

<p align="center">
  <img src="docs/post/img/time-left.svg" width="760" alt="Minutes a task still needs, by minutes it has already run. The 1-in-10 line climbs from 6.8 to 26.7 minutes; the typical line from 43 seconds to 4.9 minutes; a countdown from the 90% ETA reaches zero at 7.4 minutes.">
</p>

A 90% upper bound, quoted before each task, fit on my first 70% of tasks and tested on the latest 301:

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
steps (8x spread), not slow ones (2x), and nothing in the prompt says how many. Once a task is running, the time it
still needs goes up, not down. Method, tables and limits: [the writeup](docs/post/i-timed-1000-agent-tasks.md).

**The point was never a better ETA.** If the finish time can't be predicted, it has to be set. Greg starts from the
deadline and fits the work to it.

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

## In Claude Code

Two plugins, one marketplace:

```
/plugin marketplace add stavrosmachinima/deadline-greg
/plugin install deadline-greg@greg
/plugin install greg-eta@greg
```

**`/greg 10m <task>`** gives your agent a deadline. It plans, guesses its own size (`Greg estimate: N tool calls`),
sees the time left after each batch of tool calls, and can't call tools after zero. It ends with Done / Not done /
What's left. `/greg stats` shows how your deadlines went. The log stays on your machine, with no prompt text. Needs
`python3`.

**greg-eta** shows the time left while a task runs, above the prompt: `⏳ ETA 3-4 min`. It reads your own past tasks
from Claude Code's logs. It shows nothing in the first minute, where most tasks end, and the range goes up when a task
runs long: with long-tailed task lengths that is the honest answer. It aims to hold 3 times in 4 (the `optimism`
setting picks 70, 75 or 80%). Replayed on my two machines it held 76% and 89%. `/eta` shows how often it held for
you. The `nudge` setting (off by default) asks Claude to keep a step list (TaskCreate, needs
`CLAUDE_CODE_ENABLE_TODO_TOOLS=1`) and logs the steps for a later estimator; the range doesn't use them yet.

Both are a beta, calibrated on one person. If you try them, `/eta feedback --history <text>` and
`/greg feedback <text>` send me your numbers, never your prompts. That is the only way to learn whether it holds for
anyone else.

## How the research agent works

The original hackathon build, a research agent with a deadline. You give it a task and a deadline. It checks the clock before every decision:

```
1. Is the time enough?        → no: say so in ~10 s, with the minimum and recommended time
2. How deep can it go?        → quick (1 round), standard (2, facts checked), deep (3, verified, reviewed)
3. Before each optional stage → do it, the writing and the delivery still fit? no: skip ahead
4. Zero                       → send the best version it has, labelled for what it is
5. Time left over?            → yours, for a follow-up question before Greg walks in
```

The quote comes from measured latencies, not model guesses. A planner splits the task into 6 to 10 parallel
research questions. Every LLM call races Claude and Gemini; the first valid answer wins. Search and page content come
from Firecrawl, phone delivery from a Telegram bot. In 23 test runs it landed on time every time; those deadlines
were generous, and tight ones are not tested yet.

Built for sales and medical reps preparing for meetings with a fixed start time.

## Run it

Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env                                   # keys, for live research
TMINUS_SIM=1 uv run uvicorn app.main:app --port 8000   # simulation: no keys needed
uv run uvicorn app.main:app --port 8000                # live
```

Open http://localhost:8000. Live mode needs at least `ANTHROPIC_API_KEY` and `FIRECRAWL_API_KEY`. Add
`GEMINI_API_KEY` for provider racing, and `TELEGRAM_BOT_TOKEN` plus `TELEGRAM_CHAT_ID` for phone delivery. Without a
search key, live runs fail every agent and fall back to an empty "cards" brief: that means you are not in sim mode.
For a terminal run, prefix the CLI command above with `TMINUS_SIM=1` to simulate it.

Demo: [demo/tminus-demo.mp4](demo/tminus-demo.mp4) (0:58, under the old name T-Minus, simulated run, long waits sped
up and labelled).

<details>
<summary><strong>Scripted demo prompts (simulation mode)</strong></summary>

These prompts get repeatable results in sim mode ([app/scenarios.py](app/scenarios.py)). They use the live
product's default timings, so the quotes match an uncalibrated real run. Simulated runs show a **Simulated** pill
and every scripted brief says so.

| # | Where | Prompt | Minutes | Expected |
|---|---|---|---|---|
| 1 | Main input | `COPD inhaler adherence in older patients: latest evidence and guideline changes, for a pulmonologist meeting` | 1 | Refused: minimum 2:00, recommended 3:10 |
| 2 | Main input | Same prompt | 5 | Deep. 3 rounds, verify, review. Delivered at about 2:00, 3 min early. 16 agents, 1 dropped |
| 3 | "Time to spare" box after run 2 | `How should inhaler device choice change for older COPD patients?` | time left | Runs inside the remaining time, same hard end |
| 4 | Sidebar, Simulate a meeting | `Elpen Pharmaceutical: latest news, products and partnerships` | 2 | Starts on its own, best effort, delivers about 25 s early |

Matching is by keyword: "COPD" for the main brief, "COPD" plus "device" for the follow-up, "Elpen" for the
calendar run. Any other prompt gets random simulated content.

</details>

## Development

```bash
uv run pytest -q                                   # the research agent
uv run --directory greg --with pytest pytest -q    # greg audit
uv run python -m app.calibrate models              # check model ids against the providers' live lists
uv run python -m app.calibrate ramp                # concurrency limits -> data/caps.json
uv run python -m app.calibrate seed "task" ...     # real runs -> measured timings in data/calibration.json
```

Until `seed` has run, quotes use default timings and the quote screen says so.
[PRODUCT.md](PRODUCT.md) is the product brief, [DESIGN.md](DESIGN.md) the design system.

<details>
<summary><strong>Layout</strong></summary>

| Path | What it is |
|---|---|
| [app/main.py](app/main.py) | FastAPI app: quote, runs, follow-ups, live event stream (SSE), replay, stats |
| [app/engine.py](app/engine.py) | Run pipeline with backward time gates and the fallback chain |
| [app/timing.py](app/timing.py) | Time quote and stage decisions, pure functions |
| [app/calibration.py](app/calibration.py) | Measured latency per step, p50 and p90 |
| [app/agents.py](app/agents.py) | Live tools: planner, research agent, lead, verifier, writer, critic, phone |
| [app/tools.py](app/tools.py) | External calls: Claude and Gemini racing, Firecrawl, Telegram |
| [app/sim.py](app/sim.py), [app/scenarios.py](app/scenarios.py) | Simulation mode and the scripted demo runs |
| [app/cli.py](app/cli.py), [app/calibrate.py](app/calibrate.py) | Terminal run and measurement scripts |
| [web/index.html](web/index.html) | The whole UI: one static page, vanilla JS, no build step |
| [greg/](greg/) | `greg audit`: stdlib only, no network |
| [experiments/](experiments/) | The timing study behind the numbers above |
| `runs/` | One JSONL event log per run, used for replay |

</details>

## FAQ

**Can it tell me when my agent will finish?**
No. Neither can your agent. [1,003 tasks say so.](docs/post/i-timed-1000-agent-tasks.md)

**Is Greg ever late?**
Not in 23 test runs. Those deadlines were generous; tight ones are next. Greg has been told.

**Does `greg audit` send my prompts anywhere?**
No network, no keys, no prompts in the output. It is under 300 lines of stdlib Python in [greg/](greg/). Read them
before 3pm.

**Only Claude Code?**
For now. Log readers for other agents are welcome as pull requests.

**Why "Greg"?**
Every company has one.

## License

[MIT](LICENSE). Short enough to read before 3pm.
