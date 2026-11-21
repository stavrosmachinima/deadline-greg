# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Primary buyer (recommended 2026-11-14, business track to validate with mentors): **sales reps before customer calls**.
Many calls a day, each with a fixed start time already in their calendar, and a visible cost when they walk in
unprepared. Executives and chiefs of staff before board or investor meetings are the second audience.
This weekend the screen is also watched by Gen AI Summit judges: projected on stage, close up on a laptop at table
visits, and in a 1080p backup video.

## Product Purpose
Deadline Greg is a research agent that takes a hard deadline as input. Given a task and the minutes available, it quotes in
about 10 seconds whether that is feasible (minimum and recommended time if not), fans the work out to dozens of
parallel sub-agents against a visible countdown, and delivers a sourced one-page brief to the screen and the phone at
or before zero. It can also start on its own when a calendar meeting is about to begin. Success: every run delivered
on time, with an honest account of what was covered, skipped and verified.

## Positioning
Other research agents take as long as they take. This one takes as long as you have. Time is an input: durations come
from measured latencies, not model guesses; breadth is bought with tokens, depth with time.

## Operating Context
- One screen, three states: input and time quote; running (countdown, stage bar, agent swarm, live brief); done
  (delivery stats, estimate vs actual).
- Side panel: on-time record, simulated calendar trigger, past runs with replay.
- Calendar (ICS) watcher starts runs unprompted; Telegram delivers the brief to the phone.
- Hackathon judging: "usefulness, craft, and aura points"; "an agent at work". The demo is the pitch.

## Capabilities and Constraints
- Stack: FastAPI backend, one static `web/index.html`, vanilla JS, `EventSource` SSE. No build step, no framework.
- Depth levels: quick (1 round), standard (2 rounds, verified), deep (3 rounds, verified, reviewed).
- Stages: round1, round2, round3, verify, synth, review, deliver. Skipped stages stay visible.
- Simulation mode (`TMINUS_SIM=1`) and replays of recorded runs must always be labelled on screen.
- Calibration defaults are flagged as unmeasured until real timings exist.

## Brand Commitments
- Name: Deadline Greg. Line: "the agent that is never late".
- Honesty labels are part of the product: SIMULATED, REPLAY, best effort/unverified, late.
- Visual direction pinned by the user: Apple style, a native macOS app with Apple Intelligence-style glow while the
  agent works.

## Evidence on Hand
- Real numbers come only from the engine (`/api/stats`): on-time count, stage estimates held. None exist yet from
  real runs; do not invent on-time records, customers, or benchmarks.

## Product Principles
1. Never late: deliver the best available brief at or before zero, every time.
2. Refuse up front: an infeasible deadline is surfaced with the minimum and recommended time before the clock starts.
3. Measured, not guessed: every time figure traces to measured latency.
4. Spend tokens to buy time: parallelism is capped only by measured rate limits.
5. Show the work honestly: sources, verification marks, skipped stages, and estimate vs actual stay visible.

## Accessibility & Inclusion
Must read from 5-15 m on a washed-out projector and in a 1080p screen recording; status is never carried by color alone.
