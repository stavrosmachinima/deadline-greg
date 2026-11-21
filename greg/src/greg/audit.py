"""The numbers behind `greg audit`, and (below) the card and the share snippet."""
import math
import statistics
from dataclasses import dataclass
from datetime import datetime

from greg.transcripts import Turn

LONG_GAP = 600.0   # s; a silent gap this long inside a task = probably waiting on the human
MIN_TASKS = 50
MIN_RUNNING = 20
ELAPSED = (30, 60, 120, 300, 600, 1200)


class NotEnoughTasks(Exception):
    def __init__(self, n: int):
        super().__init__(n)
        self.n = n


@dataclass(frozen=True)
class Summary:
    n: int
    left_out: int
    projects: int
    first: float
    last: float
    p50: float
    p90: float
    longest: float
    running: tuple[tuple[int, float, float, float], ...]  # (elapsed s, share, left q0.5, left q0.9)
    t50: int
    t90: int
    s50: float | None
    s90: float | None
    eta: float
    n_test: int
    coverage: float
    ratio: float


def q(xs: list, p: float):
    """Conformal rank ceil(p(n+1)), capped at n, same as app/calibration.py."""
    xs = sorted(xs)
    return xs[min(math.ceil(p * (len(xs) + 1)), len(xs)) - 1]


def summarize(turns: list[Turn]) -> Summary:
    kept = sorted((t for t in turns if t.gap < LONG_GAP and not t.asked), key=lambda t: t.start)
    if len(kept) < MIN_TASKS:
        raise NotEnoughTasks(len(kept))
    d = [t.dur for t in kept]
    running = []
    for e in ELAPSED:
        left = [x - e for x in d if x > e]
        if len(left) >= MIN_RUNNING:
            running.append((e, len(left) / len(d), q(left, 0.5), q(left, 0.9)))
    tools = [len(t.tool_ts) for t in kept]
    per = [t.dur / len(t.tool_ts) for t in kept if len(t.tool_ts) >= 3]
    cut = int(len(kept) * 0.7)
    bound = q(d[:cut], 0.9)
    test = d[cut:]
    return Summary(
        n=len(kept), left_out=len(turns) - len(kept), projects=len({t.project for t in kept}),
        first=kept[0].start, last=kept[-1].start, p50=q(d, 0.5), p90=q(d, 0.9), longest=max(d),
        running=tuple(running), t50=q(tools, 0.5), t90=q(tools, 0.9),
        s50=q(per, 0.5) if per else None, s90=q(per, 0.9) if per else None,
        eta=bound, n_test=len(test), coverage=sum(x <= bound for x in test) / len(test),
        ratio=statistics.median(bound / x for x in test))


# ---- card and share snippet: wording is fixed by the design spec, section 3 and 4 ----

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fmt_dur(s: float) -> str:
    if s < 90:
        return f"{s:.0f} s"
    return f"{s / 60:.1f} min" if s < 5400 else f"{s / 3600:.1f} h"


def fmt_span(first: float, last: float) -> str:
    a, b = datetime.fromtimestamp(first), datetime.fromtimestamp(last)
    start = f"{a.day} {MONTHS[a.month - 1]}" + (f" {a.year}" if a.year != b.year else "")
    return f"{start} to {b.day} {MONTHS[b.month - 1]} {b.year}"


def _elapsed(e: int) -> str:
    return f"{e} s" if e < 60 else f"{e // 60} min"


def _lines(rows: list[str]) -> list[str]:
    return [r.rstrip() for r in rows]


def card(s: Summary) -> str:
    out = ["Deadline Greg audit of your Claude Code tasks",
           f"{s.n:,} tasks in {s.projects:,} project{'s' if s.projects != 1 else ''}, {fmt_span(s.first, s.last)}"]
    if s.left_out > 0:
        out.append(f"{s.left_out:,} more left out: they probably waited on you (a question, or 10+ silent minutes)")
    out += ["", "How long a task takes"]
    out += _lines([f"  {'typical':<21}{fmt_dur(s.p50)}",
                   f"  {'1 in 10 takes over':<21}{fmt_dur(s.p90):<10}({s.p90 / s.p50:.1f}x the typical task)",
                   f"  {'longest':<21}{fmt_dur(s.longest)}"])
    if s.running:
        out += ["", "Once a task is running",
                f"  {'still running after':<22}{'share of tasks':<17}{'typical time left':<20}1 in 10 needs over"]
        out += _lines([f"  {_elapsed(e):<22}{share:<17.0%}{fmt_dur(l50):<20}{fmt_dur(l90)}"
                       for e, share, l50, l90 in s.running])
        if s.running[-1][2] > s.p50:
            out.append("  The longer a task has run, the more time it still needs.")
    steps = s.t90 / max(s.t50, 1)
    out += ["", "What makes a task long",
            f"  {'tool calls per task':<22}typical {s.t50:<8}1 in 10 over {s.t90:<9}({steps:.1f}x)"]
    if s.s50 is not None:
        per = s.s90 / s.s50
        out.append(f"  {'time per tool call':<22}typical {fmt_dur(s.s50):<8}1 in 10 over {fmt_dur(s.s90):<9}({per:.1f}x)")
        if steps > per:
            out.append("  The number of steps varies more than the time each step takes.")
    out += ["", "An honest ETA, quoted before a task starts",
            f"  A 90% ETA from your history says {fmt_dur(s.eta)}, whatever the task.",
            f"  On your latest {s.n_test:,} tasks it held {s.coverage:.0%} of the time (goal: 90%).",
            f"  For the median task it was {s.ratio:.1f}x the real time."]
    if s.ratio >= 5 and s.coverage >= 0.85:
        out.append("  Honest, but too wide to plan with.")
    out += ["", "Read on this machine. Nothing was sent anywhere.", "Share an anonymous summary: greg audit --share"]
    return "\n".join(out)


def share(s: Summary) -> str:
    days = (datetime.fromtimestamp(s.last).date() - datetime.fromtimestamp(s.first).date()).days + 1
    rows = ["| | typical | 1 in 10 over |", "|---|---|---|", f"| time per task | {fmt_dur(s.p50)} | {fmt_dur(s.p90)} |"]
    if s.running:
        e, _, l50, l90 = s.running[-1]
        rows.append(f"| time left once past {_elapsed(e)} | {fmt_dur(l50)} | {fmt_dur(l90)} |")
    rows.append(f"| tool calls per task | {s.t50} | {s.t90} |")
    if s.s50 is not None:
        rows.append(f"| time per tool call | {fmt_dur(s.s50)} | {fmt_dur(s.s90)} |")
    return "\n".join([
        f"**My Claude Code tasks, timed by [Deadline Greg](https://github.com/stavrosmachinima/deadline-greg)**: "
        f"{s.n:,} tasks over {days:,} days", "", *rows, "",
        f"A 90% ETA quoted up front held {s.coverage:.0%} of the time and was {s.ratio:.1f}x the real time "
        "for the median task.", "",
        "<sub>Made with `greg audit --share`: aggregate numbers, computed on my machine.</sub>"])
