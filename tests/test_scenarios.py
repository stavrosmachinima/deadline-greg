"""Scripted demo scenarios: the demo prompts get the promised quotes and outcomes."""
import asyncio

import pytest

from app import scenarios, timing
from app.engine import run
from app.sim import SimTools, cal_and_cap

COPD = "COPD inhaler adherence in older patients: latest evidence and guideline changes, for a pulmonologist meeting"
ELPEN = "Elpen Pharmaceutical: latest news, products and partnerships"
DEVICE = "How should inhaler device choice change for older COPD patients?"


@pytest.fixture
def instant(monkeypatch):
    monkeypatch.setattr(scenarios, "DELAY", {k: (0, 0) for k in scenarios.DELAY})

    async def no_phone(md, stats):
        return True
    monkeypatch.setattr(scenarios, "phone", no_phone)


def go(task, deadline, level=None):
    s = scenarios.match(task)
    events = []
    out = asyncio.run(run(task, s.plan()["questions"], deadline, SimTools(), scenarios.CAL, scenarios.CAP,
                          lambda type, **d: events.append({"type": type, **d}), level))
    return out, events


def quote(task):
    s = scenarios.match(task)
    return timing.quote(len(s.plan()["questions"]), s.min_level, *cal_and_cap(task))


def test_matching():
    assert scenarios.match(COPD).title.startswith("COPD inhaler adherence")
    assert scenarios.match(DEVICE).title.startswith("Inhaler device choice")
    assert scenarios.match(ELPEN).title.startswith("Elpen")
    assert scenarios.match("Call with Acme") is None
    assert cal_and_cap("Call with Acme")[0]["subagent"] < scenarios.CAL["subagent"]


def test_copd_quotes_deep_at_5_min_and_refuses_1_min():
    q = quote(COPD)
    assert (q["minimum_s"], q["recommended_s"]) == (120.0, 190.0)
    assert timing.decide(q, "standard", 300) == "deep"
    assert timing.decide(q, "standard", 60) is None


def test_delays_stay_inside_stage_cuts():
    d, cal, s = scenarios.DELAY, scenarios.CAL, timing.SAFETY
    for op in ("subagent", "verify", "synth", "draft"):
        assert d[op][1] < cal[op] * s
    assert d["lead"][1] + d["subagent"][1] < (cal["lead"] + cal["subagent"]) * s
    assert d["critique"][1] + d["revise"][1] < (cal["critique"] + cal["revise"]) * s
    assert d["plan"][1] < 9.0  # quote planner cap


def test_copd_deep_run(instant):
    out, ev = go(COPD, 300, "deep")
    assert out["kind"] == "revised" and out["level"] == "deep"
    assert out["dropped"] == 1 and out["rounds"] == 3
    md = out["brief_md"]
    assert scenarios.TAG in md and "✓" in md
    assert scenarios.match(COPD).bottom in md
    assert [e["ok"] for e in ev if e["type"] == "phone"] == [True]


def test_elpen_and_device_runs(instant):
    out, _ = go(ELPEN, 120)
    assert out["kind"] == "revised" and scenarios.TAG in out["brief_md"] and out["dropped"] == 1
    out, _ = go(DEVICE, 120, "quick")
    assert out["kind"] == "synth" and out["rounds"] == 1 and out["dropped"] == 0
    assert scenarios.match(DEVICE).bottom in out["brief_md"]
