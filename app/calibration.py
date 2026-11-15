"""Measured latency per op: last 200 samples, p50/p90, one JSON file."""
import json
import math
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "calibration.json"
KEEP = 200  # ~10-25 runs of sub-agent samples; one run is correlated, not 50 independent draws
# ponytail: placeholder p90s used only until `python -m app.calibrate` measures real ones;
# the quote is flagged uncalibrated while any op it needs is still on a default.
DEFAULTS = {"plan": 6.0, "subagent": 25.0, "lead": 8.0, "verify": 15.0, "synth": 20.0,
            "critique": 10.0, "revise": 15.0, "draft": 10.0, "deliver": 2.0}


def _load() -> dict:
    try:
        return json.loads(PATH.read_text())
    except (OSError, ValueError):
        return {}


_samples: dict = _load()


def record(op: str, seconds: float) -> None:
    xs = _samples.setdefault(op, [])
    xs.append(round(seconds, 3))
    del xs[:-KEEP]
    PATH.parent.mkdir(exist_ok=True)
    PATH.write_text(json.dumps(_samples))


def pct(op: str, p: float) -> float | None:
    """Conformal rank ceil(p(n+1)): a new sample lands at or below it with probability >= p,
    any distribution, if samples are exchangeable. Nearest rank ceil(pn) gave only 82% at n=10 for p=0.9."""
    xs = sorted(_samples.get(op) or [])
    if not xs:
        return None
    # ponytail: below the rank (n < 9 for p90) the max covers only n/(n+1); the 1.2 SAFETY factor absorbs it
    return xs[min(math.ceil(p * (len(xs) + 1)), len(xs)) - 1]


def table() -> dict:
    """op -> p90 seconds, measured where available."""
    return {op: pct(op, 0.9) or d for op, d in DEFAULTS.items()}


def measured() -> list:
    return [op for op in DEFAULTS if _samples.get(op)]


def summary() -> dict:
    return {op: {"p50": pct(op, 0.5), "p90": pct(op, 0.9), "n": len(_samples.get(op, [])),
                 "default": DEFAULTS[op]} for op in DEFAULTS}
