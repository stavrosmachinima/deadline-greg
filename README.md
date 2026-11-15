# T-Minus

**The research agent that is never late.** Other research agents take as long as they take. T-Minus takes as
long as you have.

Give it a task and the minutes you have. In about 10 seconds it says whether that is enough. If it is not, it
gives the minimum and recommended time before the clock starts. If it is, it fans the work out to parallel
research agents against a visible countdown, and delivers a sourced one-page brief to the screen and your phone
at or before zero.

Built for the Gen AI Summit hackathon. Primary user: sales and medical reps preparing for visits with a fixed
start time. See [PRODUCT.md](PRODUCT.md) for the product brief and [DESIGN.md](DESIGN.md) for the design system.

## How it works

1. **Quote.** A planner turns the task into 6 to 10 parallel research questions and picks the depth the task
   needs. The time quote comes from measured latencies, not model guesses.
2. **Run.** Stages run in order: research rounds, verification against independent sources, writing, review.
   Before each optional stage the engine checks that the stage, the writing and the delivery still fit in the
   time left. If they don't, it skips ahead.
3. **Deliver.** At zero it sends the best version it has, and labels it: reviewed brief, brief, early draft, or
   sourced raw findings. Time it didn't need goes back to you for a follow-up question.

| Depth | What it buys |
|---|---|
| Quick | 1 research round, sourced brief |
| Standard | 2 rounds, facts verified against a second source |
| Deep | 3 rounds, verified, brief reviewed before sending |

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

Recorded walkthrough with voiceover: [demo/tminus-demo.mp4](demo/tminus-demo.mp4) (0:58, simulated run, long waits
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
