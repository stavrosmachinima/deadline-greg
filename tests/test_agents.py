import asyncio

from app import agents, calibration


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
