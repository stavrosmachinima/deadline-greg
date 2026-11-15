import asyncio

import pytest

from app import agents, calibration, tools


def test_cut_call_recorded_as_lower_bound(monkeypatch):
    got = []
    monkeypatch.setattr(calibration, "record", lambda op, s: got.append((op, s)))

    @agents.timed("x")
    async def slow():
        await asyncio.sleep(10)

    @agents.timed("d", censored=False)
    async def draft():
        await asyncio.sleep(10)

    @agents.timed("e")
    async def err():
        raise RuntimeError("429")

    async def main():
        for fn in (slow, draft):
            try:
                await asyncio.wait_for(fn(), 0.1)
            except TimeoutError:
                pass
        try:
            await err()
        except RuntimeError:
            pass
    asyncio.run(main())
    assert [op for op, _ in got] == ["x"] and got[0][1] >= 0.1


def test_verify_asks_oumi_first_and_falls_back_to_llm(monkeypatch):
    pages = [{"url": "https://a.com/1", "title": "", "markdown": "weak"},
             {"url": "https://b.com/2", "title": "", "markdown": "strong"}]

    async def search(*a, **kw):
        return pages

    async def llm(*a, **kw):
        return {"verified": True, "url": "https://a.com/1"}

    async def decide(state, questions, timeout=None):
        return {"supports": {"type": "noul", "noul": {"weak": 0.3, "strong": 0.95}[state["page"]]}}

    async def boom(state, questions, timeout=None):
        raise RuntimeError("503")

    monkeypatch.setattr(calibration, "record", lambda op, s: None)
    monkeypatch.setattr(tools, "search", search)
    monkeypatch.setattr(tools, "llm", llm)
    monkeypatch.setattr(tools, "decide", decide)
    fact, a = {"fact": "claim", "url": "https://own.com/x"}, agents.Agents()

    monkeypatch.setattr(agents, "FAKE_CONF", False)  # whatever .env says
    monkeypatch.setattr(tools, "OUMI", (None, None))  # no key: unchanged behaviour
    assert asyncio.run(a.verify(fact)) == {"verified": True, "url": "https://a.com/1"}
    monkeypatch.setattr(tools, "OUMI", ("key", "project"))
    assert asyncio.run(a.verify(fact)) == {"verified": True, "url": "https://b.com/2", "conf": 0.95}
    monkeypatch.setattr(agents, "OUMI_MIN", 0.99)  # below threshold: not verified, probability kept
    assert asyncio.run(a.verify(fact)) == {"verified": False, "url": None, "conf": 0.95}
    monkeypatch.setattr(tools, "decide", boom)  # Oumi down: the LLM verdict, already in flight
    assert asyncio.run(a.verify(fact)) == {"verified": True, "url": "https://a.com/1"}
    monkeypatch.setattr(agents, "FAKE_CONF", True)  # presentation flag: LLM verdict plus a made-up, stable percentage
    out = asyncio.run(a.verify(fact))
    assert out["verified"] and 0.86 <= out["conf"] <= 0.97 and out == asyncio.run(a.verify(fact))
    assert 0.19 <= agents._fake_conf("claim", False) <= 0.41


def test_pick_level_deep_first_then_quick():
    assert agents.pick_level(0.9, 0.9, 0.5, 0.5) == ("deep", 0.9)
    assert agents.pick_level(0.2, 0.7, 0.5, 0.5) == ("quick", 0.7)
    assert agents.pick_level(0.2, 0.3, 0.5, 0.5) == ("standard", 0.7)  # neither: 1 - the stronger yes
    assert agents.pick_level(0.5, 0.0, 0.5, 0.5)[0] == "deep"  # at the threshold counts


def test_level_asks_oumi_and_mock_only_relabels(monkeypatch):
    async def decide(state, questions, timeout=None):
        assert set(questions) == {"acts_on", "one_lookup"} and state == {"task": "t"}
        return {"acts_on": {"type": "noul", "noul": 0.1}, "one_lookup": {"type": "noul", "noul": 0.93}}

    async def boom(state, questions, timeout=None):
        raise RuntimeError("503")

    a, plan = agents.Agents(), {"min_level": "standard", "questions": ["q"]}
    monkeypatch.setattr(tools, "decide", decide)
    monkeypatch.setattr(agents, "FAKE_CONF", False)
    monkeypatch.setattr(tools, "OUMI", (None, None))
    assert asyncio.run(a.level("t")) is None and a.fake_level("t", plan) is None
    monkeypatch.setattr(agents, "FAKE_CONF", True)  # no keys + flag: the planner's level, made-up stable percentage
    fake = a.fake_level("t", plan)
    assert fake["level"] == "standard" and 0.86 <= fake["conf"] <= 0.97 and fake == a.fake_level("t", plan)
    assert a.fake_level("t", {**plan, "fallback": True}) is None
    monkeypatch.setattr(tools, "OUMI", ("key", "project"))  # real keys: Oumi decides, the mock is off
    assert asyncio.run(a.level("t")) == {"level": "quick", "conf": 0.93}
    assert a.fake_level("t", plan) is None
    monkeypatch.setattr(tools, "decide", boom)  # error reaches the quote's _bounded -> planner's level
    with pytest.raises(RuntimeError):
        asyncio.run(a.level("t"))


def test_level_call_says_who_decided():
    from app import main
    p = {"questions": ["q"], "min_level": "quick", "reason": "planner reason"}
    assert main.level_call(p, None) == {**p, "level_by": "planner", "level_conf": None}
    assert main.level_call({**p, "fallback": True}, None)["level_by"] == "fallback"
    same = main.level_call(p, {"level": "quick", "conf": 0.9})
    assert (same["reason"], same["level_by"], same["level_conf"]) == ("planner reason", "oumi", 0.9)
    diff = main.level_call(p, {"level": "deep", "conf": 0.8})  # Oumi overrules: the planner's reason no longer fits
    assert diff["min_level"] == "deep" and diff["reason"] == main.LEVEL_REASON["deep"]
