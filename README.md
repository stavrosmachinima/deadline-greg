<p align="center">
  <img src="assets/greg.svg" width="480" alt="Greg, tapping his watch: 3pm sharp. 15 minutes, you hear me? Is it done yet?">
</p>

<h1 align="center">Deadline Greg</h1>

<p align="center">
  <em>Greg wants it by 3pm sharp. Greg gets it by 2:58.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12%2B-111111?style=flat-square" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/agents-Claude%20%C2%B7%20Gemini-111111?style=flat-square" alt="Claude and Gemini">
  <img src="https://img.shields.io/badge/search-Firecrawl-111111?style=flat-square" alt="Firecrawl">
  <img src="https://img.shields.io/badge/built%20at-Gen%20AI%20Summit%20Athens-111111?style=flat-square" alt="Built at Gen AI Summit Athens">
</p>

---

## Time your own agent: `greg audit`

I timed 1,003 of my own Claude Code tasks. An honest 90% ETA, quoted before each task, held 94% of the time, and for
the median task it was 15 times longer than the real time. Nothing I tried got it below 12 times.
[Read why](docs/post/i-timed-1000-agent-tasks.md). Then time yours:

```sh
uvx --from "git+https://github.com/stavrosmachinima/deadline-greg#subdirectory=greg" greg audit
```

<p align="center">
  <img src="docs/post/img/card.svg" width="640" alt="greg audit card: 1,003 tasks in 34 projects, typical 43 s, 1 in 10 over 6.8 min, an honest 90% ETA held 94% of the time and was 15.0x the real time.">
</p>

No keys, no network, nothing leaves your machine. It prints numbers, never your prompts: the typical task, the
1-in-10 tail, how much time a running task still needs, and what an honest 90% ETA would have looked like for you.
It only sees the transcripts Claude Code still keeps (old ones are deleted after `cleanupPeriodDays`, a Claude Code
setting). `greg audit --share` prints an anonymous summary;
[paste it in Discussions](https://github.com/stavrosmachinima/deadline-greg/discussions) to compare with others.
Needs [uv](https://docs.astral.sh/uv/) and Python 3.10+.

## Why Greg

Every company has a Greg.

> "I want this done by 3pm sharp."
>
> "I want it done in 15 minutes. You hear me?"

Greg doesn't care how long the research takes. Greg cares when it lands. Deadline Greg is a tool to make Greg happy.

Give it the task and Greg's deadline. In about 10 seconds it tells you whether the time is enough. If it is not, you get
the minimum and the recommended time before the clock starts, so you can push back on Greg with numbers. If it is,
dozens of research agents work in parallel against a visible countdown, and a sourced one-page brief reaches your
screen and your phone before zero. In 23 test runs it landed on time every time; those deadlines were generous, and
tight ones are not tested yet.

Other research agents take as long as they take. This one takes as long as Greg gives you.

Primary user: sales and medical reps preparing for meetings with a fixed start time. See [PRODUCT.md](PRODUCT.md) for
the product brief and [DESIGN.md](DESIGN.md) for the design system.

## What Greg gets

| You have | Greg gets |
|---|---|
| Not enough time | An honest "no", with the minimum and recommended time, in about 10 s |
| A few minutes | Quick: 1 research round, sourced brief |
| More | Standard: 2 rounds, facts checked against a second source |
| Plenty | Deep: 3 rounds, verified, brief reviewed before it is sent |
| Time left over | It goes back to you, for a follow-up question before Greg walks in |

## How it works

1. **Quote.** A planner turns the task into 6 to 10 parallel research questions and picks the depth the task
   needs. The time quote comes from measured latencies, not model guesses.
2. **Run.** Stages run in order: research rounds, verification against independent sources, writing, review.
   Before each optional stage the engine checks that the stage, the writing and the delivery still fit in the
   time left. If they don't, it skips ahead.
3. **Deliver.** At zero it sends the best version it has, and labels it: reviewed brief, brief, early draft, or
   sourced raw findings. Time it didn't need goes back to you for a follow-up question.

Every LLM call races Claude and Gemini; the first valid answer wins. Web search and page content come from
Firecrawl. Delivery to the phone is a Telegram bot.

## Run it

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env    # add keys for live research
```

**Simulation mode** needs no keys. Use it for UI work and the stage demo:

```bash
TMINUS_SIM=1 uv run uvicorn app.main:app --port 8000
```

**Live mode** needs at least `ANTHROPIC_API_KEY` and `FIRECRAWL_API_KEY`. Add `GEMINI_API_KEY` for provider
racing, and `TELEGRAM_BOT_TOKEN` plus `TELEGRAM_CHAT_ID` for phone delivery:

```bash
uv run uvicorn app.main:app --port 8000
```

Open http://localhost:8000. Without a search key, live runs fail every agent and fall back to an empty
"cards" brief: that means you are not in sim mode.

**Terminal run** (exit code 0 on time, 1 late, 2 refused):

```bash
uv run python -m app.cli "brief me on Mistral AI" --minutes 3
```

## Demo script (simulation mode)

Recorded walkthrough with voiceover: [demo/tminus-demo.mp4](demo/tminus-demo.mp4) (0:58, recorded under the old name T-Minus, simulated run, long waits
sped up and labelled).

These prompts get scripted, repeatable results in sim mode ([app/scenarios.py](app/scenarios.py)). They use the
live product's default timings, so the quotes match an uncalibrated real run. Simulated runs show a
**Simulated** pill and every scripted brief says so.

| # | Where | Prompt | Minutes | Expected |
|---|---|---|---|---|
| 1 | Main input | `COPD inhaler adherence in older patients: latest evidence and guideline changes, for a pulmonologist meeting` | 1 | Refused: minimum 2:00, recommended 3:10 |
| 2 | Main input | Same prompt | 5 | Deep. 3 rounds, verify, review. Delivered at about 2:00, 3 min early. 16 agents, 1 dropped |
| 3 | "Time to spare" box after run 2 | `How should inhaler device choice change for older COPD patients?` | time left | Runs inside the remaining time, same hard end |
| 4 | Sidebar, Simulate a meeting | `Elpen Pharmaceutical: latest news, products and partnerships` | 2 | Starts on its own, best effort, delivers about 25 s early |

Matching is by keyword: "COPD" for the main brief, "COPD" plus "device" for the follow-up, "Elpen" for the
calendar run. Any other prompt gets random simulated content.

## Before presenting live

```bash
uv run python -m app.calibrate models               # check model ids against the providers' live lists
uv run python -m app.calibrate ramp                 # concurrency limits -> data/caps.json
uv run python -m app.calibrate seed "task" ...      # real runs -> measured timings in data/calibration.json
```

Until `seed` has run, quotes use default timings and the quote screen says so. Rerun on the demo network.

## Tests

```bash
uv run pytest -q
```

## Layout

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
| `runs/` | One JSONL event log per run, used for replay |
| [tasks/](tasks/) | Build plan, status and notes |
