"""Does tools.llm fail over when the primary provider is SLOW (not erroring)? Real app.tools, fake providers, no network."""
import asyncio, sys, time
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from app import tools

async def slow(role, system, prompt, schema, max_tokens):
    await asyncio.sleep(1e9)
async def fast(role, system, prompt, schema, max_tokens):
    await asyncio.sleep(0.2); return "ok"
async def err(role, system, prompt, schema, max_tokens):
    raise tools.LLMError("429")

tools.PROVIDERS, tools.PRIMARY = ["anthropic", "gemini"], "anthropic"

async def case(label, primary, role):
    tools.CALL = {"anthropic": primary, "gemini": fast}
    t = time.monotonic()
    try:
        r = await tools.llm(role, "s", "p", 2.0)
    except Exception as e:
        r = f"FAILED {type(e).__name__}"
    print(f"{label:46} role={role:8} -> {r!s:22} after {time.monotonic() - t:.2f}s")

async def main():
    await case("primary errors fast (429), secondary healthy", err, "extract")
    await case("primary hangs/slow,       secondary healthy", slow, "extract")
    await case("primary hangs/slow,       secondary healthy", slow, "verify")
    await case("primary hangs/slow,       secondary healthy", slow, "draft")
    await case("primary hangs/slow,       secondary healthy", slow, "synth")
asyncio.run(main())
