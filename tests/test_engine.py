"""Gate behaviour: the run delivers before the deadline no matter what the tools do."""
import asyncio
import time

import pytest

from app import timing
from app.engine import run


@pytest.fixture(autouse=True)
def small_reserve(monkeypatch):
    monkeypatch.setattr(timing, "MIN_RESERVE", 0.1)

# tiny calibrated costs so a few seconds allows every stage
CAL = {"subagent": 0.2, "lead": 0.1, "verify": 0.1, "synth": 0.2,
       "critique": 0.1, "revise": 0.1, "deliver": 0.05}


class RateLimited(Exception):
    pass


class Fake:
    def __init__(self, hang=(), fail=()):
        self.hang, self.fail = set(hang), set(fail)

    async def _act(self, name, dt, value):
        if name in self.hang:
            await asyncio.sleep(1e9)
        if name in self.fail:
            raise RateLimited(name)
        await asyncio.sleep(dt)
        return value

    async def subagent(self, q):
        if "hang" in q:
            await asyncio.sleep(1e9)
        if "fail" in q:
            raise RuntimeError("boom")
        if "429" in q:
            raise RateLimited("429")
        return await self._act("subagent", 0.1, [{"fact": f"fact about {q}", "url": "http://x/" + q}])

    async def lead(self, task, facts):
        return await self._act("lead", 0.05, ["follow-up question"])

    async def verify(self, fact):
        return await self._act("verify", 0.05, {"verified": True, "url": "http://y"})

    async def synth(self, task, facts):
        return await self._act("synth", 0.1, "# Synth brief")

    async def critique(self, task, brief):
        return await self._act("critique", 0.05, "tighten it")

    async def revise(self, task, brief, notes):
        return await self._act("revise", 0.05, "# Revised brief")

    async def draft(self, task, facts):
        return await self._act("draft", 0.05, "# Draft brief")

    async def phone(self, md, stats):
        return await self._act("phone", 0.01, True)


def go(tools, questions=("a", "b", "c"), deadline=3.0, level=None):
    events = []
    t0 = time.monotonic()
    out = asyncio.run(run("task", list(questions), deadline, tools, CAL, 8,
                          lambda type, **d: events.append({"type": type, **d}), level))
    return out, events, time.monotonic() - t0


def delivered(events):
    return [e for e in events if e["type"] == "delivered"]


def test_happy_path_reaches_revised_brief_on_time():
    out, ev, dt = go(Fake())
    assert dt < 3.0
    assert len(delivered(ev)) == 1
    assert out["kind"] == "revised"
    assert out["rounds"] == 3 and out["verified"] and out["reviewed"]
    # every stage finished inside its estimate with nothing cut: the quote held
    assert [e["held"] for e in ev if e["type"] == "stage_done"] == [True] * 6


def test_hung_and_failing_subagents_still_deliver_on_time():
    out, ev, dt = go(Fake(), questions=("ok1", "hang", "fail", "429", "ok2"))
    assert dt < 3.0
    assert delivered(ev)
    assert "fact about ok1" in out["brief_md"] or out["kind"] in ("revised", "synth", "draft")
    assert out["dropped"] >= 1  # the hung agent was cancelled and reported


def test_hung_synth_ships_insurance_draft():
    out, ev, dt = go(Fake(hang={"synth"}))
    assert dt < 3.0
    assert out["kind"] == "draft"
    assert "Draft brief" in out["brief_md"]


def test_everything_hangs_ships_cards_on_time():
    out, ev, dt = go(Fake(hang={"subagent", "lead", "verify", "synth", "draft", "critique", "revise"}))
    assert dt < 3.0
    assert out["kind"] == "cards"
    assert delivered(ev)


def test_rate_limited_synth_and_hung_phone_still_on_time():
    out, ev, dt = go(Fake(fail={"synth"}, hang={"phone"}))
    assert delivered(ev)[0]["t"] < 3.0
    assert dt < 3.1  # phone send is bounded by the deadline
    assert out["kind"] == "draft"


def test_short_deadline_skips_optional_rounds():
    out, ev, dt = go(Fake(), deadline=0.8)
    assert delivered(ev)[0]["t"] < 0.8
    assert out["rounds"] == 1
    assert any(e["type"] == "stage_decision" for e in ev)


def test_straggler_cut_at_budget_keeps_quoted_level():
    # one hung agent must not eat the time the quote allotted to round 2
    out, ev, dt = go(Fake(), questions=("a", "b", "hang"), deadline=3.0)
    r1 = next(e for e in ev if e["type"] == "stage_done")
    assert r1["seconds"] <= r1["est_s"] + 0.05
    assert r1["held"] is False  # cut at its estimate: the estimate did not hold
    assert out["rounds"] >= 2


def test_stage_started_behind_schedule_does_not_count_against_estimate():
    # 0.3 s is below the minimum (best effort): synth gets less than its estimate, so a timeout is untested
    out, ev, dt = go(Fake(hang={"synth"}), deadline=0.3)
    synth = next(e for e in ev if e["type"] == "stage_done" and e["stage"] == "synth")
    assert synth["held"] is None


def test_quoted_standard_delivers_early_without_review():
    out, ev, dt = go(Fake(), level="standard")
    assert out["kind"] == "synth" and out["rounds"] == 2
    assert out["level"] == "standard" and out["quoted"] == "standard"
    assert not any(e["type"] == "stage_started" and e["stage"] == "review" for e in ev)
    assert out["t_minus"] > 1.0  # spare time handed back


class LeadOnce(Fake):
    """Lead output scripted per call: None = failure."""
    def __init__(self, *outs):
        super().__init__()
        self.outs = list(outs)

    async def lead(self, task, facts):
        out = self.outs.pop(0) if self.outs else ["follow-up question"]
        if out is None:
            raise RateLimited("lead")
        return out


def test_lead_failure_is_retried_not_terminal():
    out, ev, dt = go(LeadOnce(None))
    assert out["rounds"] == 3 and out["level"] == "deep"


def test_lead_no_gaps_stops_rounds_without_lowering_level():
    out, ev, dt = go(LeadOnce([]))
    assert out["rounds"] == 1 and out["saturated"]
    assert out["level"] == "deep"


def test_level_comes_from_outcomes_not_stages_started():
    class Unverified(Fake):
        async def verify(self, fact):
            return {"verified": False}
    out, ev, dt = go(Unverified())
    assert out["rounds"] == 3 and out["verified"] and out["kind"] == "revised"
    assert out["verified_facts"] == 0 and out["level"] == "quick"
