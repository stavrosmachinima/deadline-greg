"""M0 measurements. Rerun on the demo network before presenting.
  python -m app.calibrate models              check model ids against the providers' live lists
  python -m app.calibrate ramp                per-provider concurrency ramp -> data/caps.json
  python -m app.calibrate seed "task" ...     real runs at a generous deadline -> data/calibration.json"""
import asyncio
import json
import sys
import time

from . import calibration, tools

LEVELS = [4, 8, 16, 32, 64]
TOPICS = ["Mistral AI", "Revolut", "Nvidia", "Spotify", "Airbus", "Siemens", "ASML", "Klarna",
          "Datadog", "Shopify", "Adyen", "Canva"]
ANGLES = ["funding", "CEO", "latest product", "revenue 2025", "competitors"]


async def models():
    for tier, mid in tools.CLAUDE.items():
        try:
            await tools._claude.models.retrieve(mid)
            print("anthropic", tier, mid, "OK")
        except Exception as e:
            print("anthropic", tier, mid, "FAIL", repr(e)[:120])
    r = await tools._http.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                              headers={"x-goog-api-key": tools.KEYS["gemini"] or ""})
    names = [m["name"].removeprefix("models/") for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    for tier, mid in tools.GEMINI.items():
        print("gemini", tier, mid, "OK" if mid in names else "NOT FOUND")
    print("gemini models available:", ", ".join(n for n in names if n.startswith("gemini")))


PROBE = {
    "firecrawl": lambda i: tools.search(f"{TOPICS[i % 12]} {ANGLES[i // 12 % 5]}", limit=3, timeout=20),
    "anthropic": lambda i: tools._call_claude("extract", "Answer in one word.", f"Capital of country #{i}?", None, 20),
    "gemini": lambda i: tools._call_gemini("extract", "Answer in one word.", f"Capital of country #{i}?", None, 20),
}


async def _timed(coro):
    t = time.monotonic()
    try:
        await asyncio.wait_for(coro, 30)
        return time.monotonic() - t, None
    except Exception as e:
        return time.monotonic() - t, repr(e)[:80]


async def ramp_one(provider):
    """Largest level with <=5% errors and p90 within 1.5x of the first level's p90."""
    best, base = 0, None
    for k in LEVELS:
        tools.SEM[provider] = asyncio.Semaphore(k)
        res = await asyncio.gather(*(_timed(PROBE[provider](i)) for i in range(k)))
        ok = sorted(s for s, err in res if not err)
        errs = [err for _, err in res if err]
        p90 = ok[max(0, -(-len(ok) * 9 // 10) - 1)] if ok else float("inf")
        base = base or p90
        print(f"{provider:9} k={k:3} ok={len(ok):3} err={len(errs):3} p90={p90:5.1f}s", errs[:1])
        if len(errs) > 0.05 * k or p90 > 1.5 * base:
            break
        best = k
    return best


async def ramp():
    caps = {}
    for p in ["firecrawl"] + tools.PROVIDERS:
        caps[p] = await ramp_one(p)
    llm = sum(caps.get(p, 0) for p in tools.PROVIDERS)  # extract fails over, so both providers count
    caps["subagent"] = max(1, min(caps["firecrawl"], llm))
    (tools.ROOT / "data").mkdir(exist_ok=True)
    (tools.ROOT / "data" / "caps.json").write_text(json.dumps(caps, indent=1))
    print("caps.json:", caps)


async def seed(tasks):
    from . import cli, engine
    engine.STRAGGLER = 10.0  # seed uncut: a 1.2x-default cut would censor exactly the tail we're measuring
    for t in tasks:
        await cli.main(t, 8)
    print(json.dumps(calibration.summary(), indent=1))


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:] or ["help"]
    if cmd == "models":
        asyncio.run(models())
    elif cmd == "ramp":
        asyncio.run(ramp())
    elif cmd == "seed" and rest:
        asyncio.run(seed(rest))
    else:
        print(__doc__)
