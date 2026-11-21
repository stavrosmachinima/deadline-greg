"""The numbers behind `greg audit`, and (below) the card and the share snippet."""
import math
import statistics
from dataclasses import dataclass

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
