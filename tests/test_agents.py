import asyncio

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
