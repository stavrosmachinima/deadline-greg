# I timed 1,000 AI agent tasks. Here's why yours can't tell you when it'll finish.

<!-- Numbers: experiments/results/{b_spike1,b_spike2,b_spike3,greg_audit}.txt, one snapshot taken 21 Nov 2026.
Images: python experiments/make_images.py. -->

Ask a coding agent how long something will take and it gives you a number. I wanted to know whether any number
could be trusted, so I timed every task in six weeks of my own Claude Code logs: 1,003 tasks across 34 projects,
10 Oct to 21 Nov 2026. A task is one prompt from me and everything the agent did until my next one.

## The short version

- The typical task took 43 seconds. One in ten took over 6.8 minutes. The longest took 90 minutes.
- Once a task is running, the time it still needs goes up, not down.
- Tasks are long because they take many steps, not because each step is slow.
- An honest 90% ETA, quoted before a task starts, does hold. For the median task it is also 15 times longer than
  the real time. Nothing I tried got it below 12 times.

## 1. The tail is long

| | time |
|---|---|
| typical task (median) | 43 s |
| 1 in 10 takes over | 6.8 min |
| 1 in 100 takes over | 27.2 min |
| longest | 89.7 min |

The 1-in-10 task takes 9.5 times as long as the typical one.

## 2. Waiting makes it worse

![Minutes a task still needs, by minutes it has already run. The 1-in-10 line climbs from 6.8 to 26.7 minutes; the typical line from 43 seconds to 4.9 minutes; a countdown from the 90% ETA reaches zero at 7.4 minutes.](img/time-left.svg)

| still running after | share of tasks | typical time left | 1 in 10 needs over |
|---|---|---|---|
| 30 s | 59% | 75 s | 9.6 min |
| 1 min | 41% | 2.1 min | 12.2 min |
| 2 min | 27% | 3.3 min | 14.1 min |
| 5 min | 14% | 3.8 min | 18.5 min |
| 10 min | 6% | 4.9 min | 26.7 min |

A task still running at 5 minutes typically needs another 3.8 minutes: five times the whole typical task. A
progress bar that counts down from a fixed estimate is most wrong at the moment you look at it.

## 3. Steps, not speed

| | typical | 1 in 10 over | spread |
|---|---|---|---|
| tool calls per task | 3 | 24 | 8.0x |
| time per tool call | 13 s | 27 s | 2.1x |

The number of tool calls tracks task time closely (correlation 0.84, on a log scale). The time per call barely
moves. So "how long will it take" is mostly "how many steps will it take", and nothing in the prompt says that.

## 4. What I tried

Each method gives a 90% upper bound before the task starts. I fit it on the first 70% of tasks in time order and
tested it on the latest 30% (301 tasks), so it never saw the future. Two scores: how often the bound held (goal 90%)
and how many times longer it was than the real task, for the median task.

| method | held | bound / real time |
|---|---|---|
| nothing: one number for every task | 94% | 15.0x |
| keywords in the prompt ("fix", "build", a question...) | 95% | 17.3x |
| prompt length | 93% | 14.5x |
| which project | 94% | 14.6x |
| the 30 most similar past prompts (local embeddings) | 96% | 14.3x |
| a local 8B model guessing the number of steps | 94% | 14.7x |
| the smaller of the last two | 93% | 12.0x |

I also tried waiting: watch the first 15 or 30 seconds (tool calls so far, prompt keywords), then bound the time
left. Best result 16.0x after 15 s (baseline 19.2x) and 16.0x after 30 s (baseline 17.2x). Even after 15 seconds,
in every group by tool calls so far, 13% to 33% of tasks ran past 5 minutes.

Every method stayed honest. None got close to a number you could plan with. The 8B model guessed a median of 0 tool
calls when the real median was 3 (rank correlation 0.23 with the real count).

## 5. So don't ask. Set it.

If the finish time can't be predicted before the task starts, it has to be set. That turns a forecasting problem into
a control problem: you give the agent a time budget, and it fits the work to the budget. It plans for the time it
has, gets told as the budget runs down, and hands over its best result when the time is up.

The `/greg` plugin in this repo does that for Claude Code, Codex and opencode: you give the agent the time, it sees
the clock after each batch of tool calls, and it can't call tools after zero.

*Update, December 2026:* an ETA up front still fails, but one shown while the task runs does not. greg-eta, the
other plugin here (also Claude Code, Codex and opencode), shows the time left from your own past tasks; replayed on
two machines it held 76% and 89% against a 75% aim, and live on my work PC it held 76% over 150 real tasks. See the [README](../../README.md) and the [ETA findings](../research/2026-11-24-eta-findings.md).

What I haven't measured yet is how well an agent keeps a budget it commits to. The next experiment: before it
starts, the agent commits to a step budget ("6 steps"), and I count how often it lands inside. Until that runs, I
make no claim about it.

Stop asking when it'll finish. Tell it when.

## Run it on your own logs

```sh
uvx --from "git+https://github.com/stavrosmachinima/deadline-greg#subdirectory=greg" greg audit
```

It reads your Claude Code logs on your machine. No keys, no network. It prints numbers, never prompts. This is
what it printed for me:

![greg audit card: 1,003 tasks in 34 projects, typical 43 s, 1 in 10 over 6.8 min, an honest 90% ETA held 94% of the time and was 15.0x the real time.](img/card.svg)

Your card will differ from mine; that is the point. `greg audit --share` prints an anonymous summary.
[Paste it in the repo's Discussions](https://github.com/stavrosmachinima/deadline-greg/discussions). When 25
people have shared theirs, I'll publish the combined numbers: is my tail typical, or is it just me?

## How I measured

- Bounds use the conformal quantile: rank ⌈0.9(n+1)⌉ of the past times. Its guarantee assumes past and future
  tasks are alike. Mine drift over time, which is why I only test on later tasks. "The smaller of the last two"
  has no guarantee; its 93% is measured, not promised.
- Task time is Claude Code's own turn timer where the log has it (809 of 1,003 tasks), otherwise first to last log
  event. Claude Code writes a timer each time the agent stops; a background job finishing can wake it again inside
  the same task (42 tasks), and then I add the timers up. The idle time between those wake-ups is not counted, so
  for those tasks the wait I sat through was longer than what I report.
- 141 tasks were left out because they probably waited on me: the agent asked a question, or the log went
  silent for 10 minutes or more. Some long shell commands look like that too.
- Interrupted tasks are left out, which hides some of the longest.
- One developer, one agent, six weeks. The scripts are in `experiments/`, the raw output in `experiments/results/`.

## Related work

- METR, "Measuring AI Ability to Complete Long Tasks" (Kwa, West et al., 2025,
  [arXiv:2503.14499](https://arxiv.org/abs/2503.14499)) measures how long a task, in human time, an agent can finish
  half the time, and finds that horizon doubling about every 7 months. It asks whether an agent finishes. I ask when.
- Conformal prediction: Angelopoulos and Bates, "A Gentle Introduction to Conformal Prediction and
  Distribution-Free Uncertainty Quantification" ([arXiv:2107.07511](https://arxiv.org/abs/2107.07511)).
- "What Would Be Enough?", Minimal Sufficient Epistemic Planning (MSEP), from the Apart Research AI x Epistemics
  sprint ([kdalampekis/what-would-be-enough-research](https://github.com/kdalampekis/what-would-be-enough-research)):
  an agent deciding what evidence is enough and when to stop. Under a deadline, when to stop is the whole question.
