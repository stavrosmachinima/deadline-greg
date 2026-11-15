"""Time quote and stage decisions. Pure functions, no I/O.

`cal` maps op name -> measured p90 seconds (see calibration.py).
Breadth is bought with tokens (parallel sub-agents), depth with time (sequential stages).
"""
import math

SAFETY = 1.2
MIN_RESERVE = 5.0  # seconds; tests shrink it to run second-scale deadlines
MAX_ROUNDS = 3
VERIFY_CLAIMS = 8
LEVELS = ["quick", "standard", "deep"]
# what each level buys: rounds, verify, review. The engine stops there (deliver early, spare time goes back to the user)
NEED = {"quick": (1, False, False), "standard": (2, True, False), "deep": (MAX_ROUNDS, True, True)}
LEVEL_STAGES = {
    "quick": ["round1", "synth", "deliver"],
    "standard": ["round1", "round", "verify", "synth", "deliver"],
    "deep": ["round1", "round", "round", "verify", "synth", "review", "deliver"],
}


def reserve(deadline_s: float) -> float:
    return max(MIN_RESERVE, 0.03 * deadline_s)


def stage_cost(stage: str, n_q: int, cal: dict, cap: int) -> float:
    waves = math.ceil(max(n_q, 1) / max(cap, 1))
    if stage == "round1":
        s = waves * cal["subagent"]
    elif stage == "round":
        # ponytail: follow-up round assumed same size as round 1; lead caps follow-ups at n_q
        s = cal["lead"] + waves * cal["subagent"]
    elif stage == "verify":
        s = math.ceil(VERIFY_CLAIMS / max(cap, 1)) * cal["verify"]
    elif stage == "review":
        s = cal["critique"] + cal["revise"]
    else:  # synth, deliver
        s = cal[stage]
    return s * SAFETY


def _with_reserve(base: float) -> float:
    # smallest D with base + reserve(D) <= D, rounded up to the next 5 s step (strictly above: slack for overhead)
    d = max(base + MIN_RESERVE, base / 0.97)
    return math.floor(d / 5) * 5 + 5.0


def quote(n_q: int, min_level: str, cal: dict, cap: int) -> dict:
    per = {lv: _with_reserve(sum(stage_cost(s, n_q, cal, cap) for s in LEVEL_STAGES[lv])) for lv in LEVELS}
    i = LEVELS.index(min_level)
    return {
        "per_level_s": per,
        "minimum_s": per[min_level],
        "recommended_s": per[LEVELS[min(i + 1, len(LEVELS) - 1)]],
    }


def decide(q: dict, min_level: str, deadline_s: float) -> str | None:
    """Highest level >= min_level that fits the deadline, or None (refuse)."""
    fits = [lv for lv in LEVELS[LEVELS.index(min_level):] if q["per_level_s"][lv] <= deadline_s]
    return fits[-1] if fits else None


def tail_s(st: dict, cal: dict, deadline_s: float) -> float:
    """Cost of the mandatory stages still ahead (synth if not done, deliver) plus reserve."""
    t = cal["deliver"] * SAFETY + reserve(deadline_s)
    if not st["synthesized"]:
        t += cal["synth"] * SAFETY
    return t


def next_stage(remaining_s: float, st: dict, n_q: int, cal: dict, cap: int, deadline_s: float = 0,
               target: str = "deep") -> str:
    """Pick the next stage, up to the target level. An optional stage starts only if it plus all mandatory
    stages fit. target=deep with a generous deadline is the old greedy behaviour (calendar runs, best effort)."""
    if st["rounds"] == 0:
        return "round"
    max_rounds, want_verify, want_review = NEED[target]
    tail = tail_s(st, cal, deadline_s)
    if not st["synthesized"]:
        if not st["verified"]:
            verify = stage_cost("verify", n_q, cal, cap) if want_verify else 0.0
            if (st["rounds"] < max_rounds and not st["exhausted"]
                    and remaining_s >= stage_cost("round", n_q, cal, cap) + verify + tail):
                return "round"
            if want_verify and remaining_s >= verify + tail:
                return "verify"
        return "synth"
    if want_review and not st["reviewed"] and remaining_s >= stage_cost("review", n_q, cal, cap) + tail:
        return "review"
    return "deliver"
