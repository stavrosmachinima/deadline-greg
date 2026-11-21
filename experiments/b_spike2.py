"""THROWAWAY SPIKE part 2 (idea B): does a LOCAL model know up front how long a turn will take?
  1. kNN: embed each prompt (nomic-embed-text); bound = p90 of the 30 most similar EARLIER turns.
  2. LLM: qwen3 8b guesses the tool-call count; bound = p90 of earlier turns with a similar guess.
Everything runs on the local ollama at $OLLAMA_URL. Prints aggregates only; the cache holds numbers, no text."""
import json, math, os, statistics as st, sys, time, urllib.request
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import b_spike as b

URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11435")
LLM = "huihui_ai/qwen3-abliterated:8b"
# outside the repo on purpose: the cache holds embeddings of private prompts
CACHE = Path.home() / ".cache" / "deadline-greg" / "b_spike2_cache.json"
K = 30
SYS = ("You estimate how much work an AI coding agent (Claude Code, working in a terminal on the user's machine) "
       "will do for one user message. Count tool calls: shell commands, file reads, file edits, web searches, "
       "sub-agents. A plain answer with no tools is 0. Reply only with JSON {\"steps\": N}.")


def post(path, body, timeout=300):
    req = urllib.request.Request(URL + path, json.dumps(body).encode(), {"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def key(t):
    return f"{t['project']}|{t['start']}"


def guess(t):
    msg = (f"End of the agent's previous reply (context):\n{t['ctx'] or '(none: first message)'}\n\n"
           f"User message:\n{t['text']}\n\nHow many tool calls will the agent make before it replies?")
    r = post("/api/chat", {"model": LLM, "stream": False, "think": False, "options": {"temperature": 0, "num_ctx": 4096},
                           "format": {"type": "object", "properties": {"steps": {"type": "integer"}}, "required": ["steps"]},
                           "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": msg}]})
    try:
        return max(0, int(json.loads(r["message"]["content"])["steps"]))
    except (ValueError, KeyError, TypeError):
        return None


def cos(a, c):
    return sum(x * y for x, y in zip(a, c))  # nomic vectors from /api/embed are unit length


def report(name, test, bounds, cov_target=0.9):
    cov = sum(t["dur"] <= x for t, x in zip(test, bounds)) / len(test)
    ratio = st.median(x / t["dur"] for t, x in zip(test, bounds))
    print(f"  {name:30s} coverage {cov:5.1%}  median bound {b.fmt(st.median(bounds))}  median bound/actual {ratio:5.1f}x")


def spearman(x, y):
    rank = lambda v: {i: r for r, i in enumerate(sorted(range(len(v)), key=lambda i: v[i]))}
    rx, ry = rank(x), rank(y)
    return st.correlation([rx[i] for i in range(len(x))], [ry[i] for i in range(len(y))])


def main():
    T = [t for t in b.turns() if t["gap"] < b.LONG_GAP and not t["asks"]]
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [t for t in T if key(t) not in cache]
    print(f"turns {len(T)}, to score {len(todo)}", flush=True)
    t0 = time.time()
    for i in range(0, len(todo), 32):  # embeddings in batches
        batch = todo[i:i + 32]
        vecs = post("/api/embed", {"model": "nomic-embed-text", "truncate": True,
                                   "input": ["clustering: " + (t["text"] if len(t["text"]) > 60 else t["ctx"][-300:] + "\n" + t["text"])
                                             for t in batch]})["embeddings"]
        for t, v in zip(batch, vecs):
            cache[key(t)] = {"emb": [round(x, 4) for x in v]}
    print(f"embedded in {time.time() - t0:.0f}s", flush=True)
    for n, t in enumerate(T, 1):
        c = cache[key(t)]
        if "steps" not in c:
            c["steps"] = guess(t)
            if n % 50 == 0:
                CACHE.parent.mkdir(parents=True, exist_ok=True)
                CACHE.write_text(json.dumps(cache))
                print(f"  guessed {n}/{len(T)}  {time.time() - t0:.0f}s", flush=True)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache))

    cut = int(len(T) * 0.7)
    cal, test = T[:cut], T[cut:]
    print(f"\nup-front 90% bound, fit on first 70% (n={len(cal)}), tested on later 30% (n={len(test)}):")
    glob = b.q([t["dur"] for t in cal], 0.9)
    report("no information (baseline)", test, [glob] * len(test))

    # kNN on prompt embeddings
    kb, kmed = [], []
    for t in test:
        e = cache[key(t)]["emb"]
        near = sorted(cal, key=lambda u: -cos(e, cache[key(u)]["emb"]))[:K]
        kb.append(b.q([u["dur"] for u in near], 0.9))
        kmed.append(b.q([u["dur"] for u in near], 0.5))
    report(f"kNN on embeddings (k={K})", test, kb)
    print(f"    corr(log kNN median, log actual) = {st.correlation([math.log(x) for x in kmed], [math.log(t['dur']) for t in test]):.2f}")

    # LLM guess of the step count
    ok = [t for t in T if cache[key(t)]["steps"] is not None]
    g = [cache[key(t)]["steps"] for t in ok]
    print(f"\n  qwen3 8b answered {len(ok)}/{len(T)}; guess p50 {b.q(g, .5)} p90 {b.q(g, .9)}")
    print(f"    spearman(guess, actual tool calls) = {spearman(g, [len(t['tool_ts']) for t in ok]):.2f}")
    print(f"    spearman(guess, actual duration)   = {spearman(g, [t['dur'] for t in ok]):.2f}")
    bucket = lambda s: 0 if s is None else 1 if s <= 1 else 2 if s <= 4 else 3 if s <= 9 else 4
    grp = defaultdict(list)
    for t in cal:
        grp[bucket(cache[key(t)]["steps"])].append(t["dur"])
    for k_ in sorted(grp):
        print(f"    guess bucket {k_}: n={len(grp[k_]):4d}  p50 {b.fmt(b.q(grp[k_], .5))}  p90 {b.fmt(b.q(grp[k_], .9))}")
    lb = [b.q(grp[bucket(cache[key(t)]['steps'])], 0.9) if len(grp[bucket(cache[key(t)]['steps'])]) >= 20 else glob
          for t in test]
    report("qwen3 8b step guess", test, lb)
    report("min(kNN, step guess)", test, [min(x, y) for x, y in zip(kb, lb)])  # ponytail: no coverage guarantee for min


if __name__ == "__main__":
    main()
