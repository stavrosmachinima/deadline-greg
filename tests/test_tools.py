import asyncio
import time

import pytest

from app import tools


def fake(delay, out=None, err=None):
    async def call(role, system, prompt, schema, max_tokens):
        await asyncio.sleep(delay)
        if err:
            raise err
        return out
    return call


@pytest.fixture
def providers(monkeypatch):
    monkeypatch.setattr(tools, "PROVIDERS", ["anthropic", "gemini"])
    monkeypatch.setattr(tools, "PRIMARY", "anthropic")
    def set_(a, g):
        monkeypatch.setattr(tools, "CALL", {"anthropic": a, "gemini": g})
    return set_


def test_failover_on_error_without_waiting(providers):
    providers(fake(0, err=tools.LLMError("429")), fake(0.05, out="from gemini"))
    t = time.monotonic()
    assert asyncio.run(tools.llm("extract", "", "", 2)) == "from gemini"
    assert time.monotonic() - t < 0.5


def test_bad_json_counts_as_failure(providers):
    providers(fake(0, out="not json"), fake(0, out='{"questions": ["q"]}'))
    schema = {"required": ["questions"]}
    assert asyncio.run(tools.llm("extract", "", "", 2, schema)) == {"questions": ["q"]}


def test_race_takes_first_valid(providers):
    providers(fake(0.5, out="slow claude"), fake(0.05, out="fast gemini"))
    t = time.monotonic()
    assert asyncio.run(tools.llm("synth", "", "", 2)) == "fast gemini"
    assert time.monotonic() - t < 0.3


def test_race_skips_fast_failure(providers):
    providers(fake(0.2, out="claude"), fake(0.01, err=tools.LLMError("500")))
    assert asyncio.run(tools.llm("plan", "", "", 2)) == "claude"


def test_timeout_is_hard(providers):
    providers(fake(5, out="late"), fake(5, out="late"))
    t = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(tools.llm("synth", "", "", 0.2))
    assert time.monotonic() - t < 0.5


def test_slow_primary_does_not_eat_the_timeout(providers):
    # failover alone only fired on fast errors; a hung primary used to time out extract/verify/draft
    providers(fake(5, out="hung claude"), fake(0.05, out="gemini"))
    for role in ("extract", "verify", "draft", "critique", "revise"):
        assert asyncio.run(tools.llm(role, "", "", 1)) == "gemini"


def test_gemini_search_one_page_per_cited_source(monkeypatch):
    resp = {"candidates": [{"groundingMetadata": {
        "groundingChunks": [{"web": {"uri": "r0", "title": "a.com"}}, {"web": {"uri": "r1", "title": "b.com"}}, {}],
        "groundingSupports": [{"segment": {"text": "s1"}, "groundingChunkIndices": [0, 1]},
                              {"segment": {"text": "s2"}, "groundingChunkIndices": [0, 2, 9]}]}}]}

    class R:
        status_code = 200
        def json(self):
            return resp

    async def post(*a, **k):
        return R()

    async def unredirect(uri):
        return f"https://{uri}.example/"

    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    monkeypatch.setattr(tools._http, "post", post)
    monkeypatch.setattr(tools, "_unredirect", unredirect)
    pages = asyncio.run(tools.search("q"))
    assert pages == [{"url": "https://r0.example/", "title": "a.com", "markdown": "s1\ns2"},
                     {"url": "https://r1.example/", "title": "b.com", "markdown": "s1"}]


def test_gemini_thinking_headroom_and_truncation(monkeypatch):
    """Gemini counts thinking against maxOutputTokens: medium synth at 2500 thought ~2.5K tokens and returned
    an empty or cut-off brief (finishReason MAX_TOKENS). Headroom for thinking; a truncated answer is a failure."""
    sent = []

    class R:
        status_code = 200
        def __init__(self, finish): self.finish = finish
        def json(self):
            return {"candidates": [{"finishReason": self.finish, "content": {"parts": [{"text": "half a bri"}]}}]}

    def post(finish):
        async def p(url, headers, json):
            sent.append(json["generationConfig"]["maxOutputTokens"])
            return R(finish)
        return p

    monkeypatch.setitem(tools.KEYS, "gemini", "k")
    monkeypatch.setattr(tools, "EFFORT", {"synth": "medium"})
    monkeypatch.setattr(tools._http, "post", post("MAX_TOKENS"))
    with pytest.raises(tools.LLMError):
        asyncio.run(tools._call_gemini("synth", "", "", None, 2500))
    assert sent[0] > 2500 + 2628  # medium: room for the most thinking measured (2628) on top of the answer
    monkeypatch.setattr(tools._http, "post", post("STOP"))
    assert asyncio.run(tools._call_gemini("draft", "", "", None, 2500)) == "half a bri"
    assert sent[1] == 2500  # low effort barely thinks: cap unchanged
