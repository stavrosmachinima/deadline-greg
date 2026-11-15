"""External calls: LLM (Claude + Gemini, racing and failover), Firecrawl search, Telegram.
Every call has a hard timeout. No retries with sleeps: on error, fail over to the other provider."""
import asyncio
import json
import os
import time
from pathlib import Path

import anthropic
import httpx

from . import calibration

ROOT = Path(__file__).resolve().parent.parent


def _load_env():
    try:
        for line in (ROOT / ".env").read_text().splitlines():
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


_load_env()

CLAUDE = {"fast": "claude-haiku-5-5", "strong": "claude-sonnet-5-5"}
# ponytail: ids from Google's model page on 2026-11-14; confirm with `python -m app.calibrate models`
GEMINI = {"fast": "gemini-3.8-flash", "strong": "gemini-4-carbon"}
TIER = {"plan": "strong", "lead": "strong", "synth": "strong", "critique": "strong", "revise": "strong",
        "extract": "fast", "verify": "fast", "draft": "fast"}
# every role "low": time is the product. Medium synth on gemini-4-carbon took 52-60s (1 in 3 hit the 60s timeout)
# vs 16-18s at low with the same length and content (probe 2026-11-15, 39 facts, 3 parallel)
EFFORT = {}
# both providers at once, first valid wins. Failover alone only covers fast errors: a slow primary ate the whole
# timeout. Tokens are not the constraint, time is.
RACE = set(TIER)  # every role

KEYS = {"anthropic": os.getenv("ANTHROPIC_API_KEY"), "gemini": os.getenv("GEMINI_API_KEY")}
PROVIDERS = [p for p in ("anthropic", "gemini") if KEYS[p]]
PRIMARY = os.getenv("TMINUS_PRIMARY", PROVIDERS[0] if PROVIDERS else "anthropic")
OUMI = (os.getenv("OUMI_API_KEY"), os.getenv("OUMI_PROJECT_ID"))  # both set = verify asks Iris first


def _caps():
    try:
        return json.loads((ROOT / "data" / "caps.json").read_text())
    except (OSError, ValueError):
        return {}


CAPS = {"anthropic": 16, "gemini": 16, "firecrawl": 8, "oumi": 16, **_caps()}  # firecrawl must be >= engine cap (main.py default 8)
SEM = {k: asyncio.Semaphore(v) for k, v in CAPS.items() if isinstance(v, int)}

_claude = anthropic.AsyncAnthropic(max_retries=0) if KEYS["anthropic"] else None
_http = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=5.0),
                          limits=httpx.Limits(max_connections=200, max_keepalive_connections=50))


class LLMError(Exception):
    pass


async def _call_claude(role, system, prompt, schema, max_tokens):
    oc = {"effort": EFFORT.get(role, "low")}
    if schema:
        oc["format"] = {"type": "json_schema", "schema": schema}
    kw = dict(model=CLAUDE[TIER[role]], max_tokens=max_tokens, system=system, output_config=oc,
              messages=[{"role": "user", "content": prompt}])
    async with SEM["anthropic"]:
        if TIER[role] == "strong":  # server-side fallback model if Sonnet declines
            r = await _claude.beta.messages.create(**kw, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        else:
            r = await _claude.messages.create(**kw)
    if r.stop_reason in ("refusal", "max_tokens"):
        raise LLMError(r.stop_reason)
    return "".join(b.text for b in r.content if b.type == "text")


async def _call_gemini(role, system, prompt, schema, max_tokens):
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "systemInstruction": {"parts": [{"text": system}]},
            # thinking counts against maxOutputTokens: medium thought up to 2628 tokens on a 2500 cap -> empty answer
            # ponytail: flat 8K headroom from 4 synth probes (2026-11-15); remeasure if a level above medium is used
            "generationConfig": {"maxOutputTokens": max_tokens + (0 if EFFORT.get(role, "low") == "low" else 8000),
                                 "thinkingConfig": {"thinkingLevel": EFFORT.get(role, "low")}}}
    if schema:  # without the schema Gemini returns valid JSON in its own shape ("missing ['facts']")
        body["generationConfig"] |= {"responseMimeType": "application/json", "responseJsonSchema": schema}
    async with SEM["gemini"]:
        r = await _http.post(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI[TIER[role]]}:generateContent",
                             headers={"x-goog-api-key": KEYS["gemini"]}, json=body)
    if r.status_code != 200:
        raise LLMError(f"gemini {r.status_code}: {r.text[:200]}")
    c = r.json()["candidates"][0]
    if c.get("finishReason") == "MAX_TOKENS":  # cut-off text would ship as a finished brief; fail, fall back
        raise LLMError("gemini max_tokens")
    return "".join(p.get("text", "") for p in c["content"]["parts"] if not p.get("thought"))


CALL = {"anthropic": _call_claude, "gemini": _call_gemini}


def _parse(text, schema):
    if not schema:
        if not text.strip():
            raise LLMError("empty")
        return text
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    data = json.loads(t)
    missing = [k for k in schema.get("required", []) if k not in data]
    if missing:
        raise LLMError(f"missing {missing}")
    return data


async def _one(provider, role, system, prompt, schema, max_tokens):
    text = await CALL[provider](role, system, prompt, schema, max_tokens)
    return _parse(text, schema)


async def llm(role, system, prompt, timeout, schema=None, max_tokens=4000):
    """Text (or parsed JSON if schema) from the role's model tier. Races providers for RACE roles,
    otherwise primary then failover. Raises on total failure or timeout."""
    if not PROVIDERS:
        raise LLMError("no LLM keys in .env")
    order = [PRIMARY] + [p for p in PROVIDERS if p != PRIMARY]
    order = [p for p in order if p in PROVIDERS]
    async with asyncio.timeout(timeout):
        if role in RACE and len(order) > 1:
            tasks = [asyncio.create_task(_one(p, role, system, prompt, schema, max_tokens)) for p in order]
            try:
                for fut in asyncio.as_completed(tasks):
                    try:
                        return await fut
                    except Exception as e:
                        last = e
                raise LLMError(f"all racers failed: {last!r}")
            finally:
                for t in tasks:
                    t.cancel()
        last = None
        for p in order:
            try:
                return await _one(p, role, system, prompt, schema, max_tokens)
            except Exception as e:  # 429, 5xx, bad JSON: next provider, no waiting
                last = e
        raise LLMError(f"all providers failed: {last!r}")


async def decide(state, questions, timeout=10.0):
    """Oumi decision model (Iris): a probability per narrow question about `state`, no generated text.
    Returns the `answers` object, e.g. {"name": {"type": "noul", "noul": 0.93}}. Callers set the hard deadline."""
    key, project = OUMI
    async with SEM["oumi"]:
        r = await _http.post("https://inference.oumi.ai/v1/systemone", headers={"X-API-Key": key}, timeout=timeout,
                             json={"model": f"projects/{project}/models/iris-latest", "state": state,
                                   "questions": questions})
    if r.status_code != 200:
        raise LLMError(f"oumi {r.status_code}: {r.text[:200]}")
    return r.json()["answers"]


async def search(query, limit=5, timeout=20.0, page_timeout=8.0):
    """Firecrawl search with page content in one request. Returns [{url, title, markdown}]."""
    key = os.getenv("FIRECRAWL_API_KEY")
    if not key:
        return await _search_gemini(query, limit, timeout)
    body = {"query": query[:500], "limit": limit, "timeout": int(timeout * 1000),
            "scrapeOptions": {"formats": [{"type": "markdown"}], "onlyMainContent": True,
                              "timeout": int(page_timeout * 1000)}}
    async with SEM["firecrawl"]:
        r = await _http.post("https://api.firecrawl.dev/v2/search", json=body,
                             headers={"Authorization": f"Bearer {key}"}, timeout=timeout + 2)
    if r.status_code != 200:
        raise RuntimeError(f"firecrawl {r.status_code}: {r.text[:200]}")
    web = (r.json().get("data") or {}).get("web") or []
    return [{"url": w.get("url"), "title": w.get("title") or "", "markdown": w.get("markdown") or w.get("description") or ""}
            for w in web if w.get("url")]


async def _search_gemini(query, limit, timeout):
    """No-Firecrawl fallback: Gemini with Google Search grounding. One page per cited source; its markdown is
    the answer text Gemini grounded in that source (not the page itself)."""
    # ponytail: grounded snippets, not full pages; Firecrawl back when a key is in .env
    body = {"contents": [{"role": "user", "parts": [{"text": "Search the web. Answer in under 150 words with concrete "
                                                     f"facts, names, numbers and dates: {query[:500]}"}]}],
            "tools": [{"google_search": {}}], "generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}}}
    async with SEM["gemini"]:
        r = await _http.post(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI['fast']}:generateContent",
                             headers={"x-goog-api-key": KEYS["gemini"]}, json=body, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"gemini search {r.status_code}: {r.text[:200]}")
    gm = r.json()["candidates"][0].get("groundingMetadata") or {}
    chunks = [c.get("web") or {} for c in gm.get("groundingChunks") or []]
    text = {}
    for s in gm.get("groundingSupports") or []:
        for i in s.get("groundingChunkIndices") or []:
            if i < len(chunks) and chunks[i].get("uri"):
                text.setdefault(i, []).append(s["segment"].get("text", ""))
    idx = list(text)[:limit]
    urls = await asyncio.gather(*(_unredirect(chunks[i]["uri"]) for i in idx))
    return [{"url": u, "title": chunks[i].get("title") or "", "markdown": "\n".join(text[i])} for i, u in zip(idx, urls)]


async def _unredirect(uri):
    """Grounding links are Google redirects; the real URL is in Location (needed for citations and verify's
    other-host check)."""
    try:
        return (await _http.head(uri, timeout=3)).headers.get("location") or uri
    except httpx.HTTPError:
        return uri


async def telegram(text, timeout=5.0):
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if os.getenv("TMINUS_PHONE_MOCK") == "1":  # ponytail: demo-video mock; real bot when round 3 needs it
        print("[phone mock] sent:", text.split("\n", 1)[0][:80])
        return True
    if not (token and chat):
        return False
    t = time.monotonic()
    try:
        r = await _http.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=timeout,
                             json={"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True})
    finally:  # real sends only: mock/unconfigured return in 0 s and would quote delivery as free
        calibration.record("deliver", time.monotonic() - t)
    return r.status_code == 200
