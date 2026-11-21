"""THROWAWAY SPIKE (idea B): can we predict how long a Claude Code turn takes?
Reads ~/.claude/projects/*/*.jsonl locally, prints aggregates only (no prompt text).
Turn = one human prompt -> everything until the next human prompt. A compaction summary is not a prompt:
the work after it belongs to the turn that was running."""
import json, math, re, statistics as st, sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path.home() / ".claude" / "projects"
LONG_GAP = 600  # s; a silent gap this long inside a turn = probably waiting on the human (permission, question)


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def prompt_text(d):
    """Human prompt text, or None if this user record is a tool result / meta / injected tag."""
    if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain") or d.get("isCompactSummary"):
        return None
    c = (d.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return None
        c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    if not isinstance(c, str) or not c.strip():
        return None
    if c.startswith("<local-command") or c.startswith("<system-reminder") or c.startswith("<task-notification"):
        return None
    return c


def category(p):
    s = p.strip().lower()
    if "<command-name>" in s:
        return "slash"
    if len(s) < 40 and re.match(r"^(yes|ok|okay|go|continue|proceed|do it|sure|y\b|nice|great|good)", s):
        return "go-ahead"
    if re.search(r"\b(fix|bug|error|broken|fails?|failing|crash|doesn'?t work|not working|wrong)\b", s):
        return "fix"
    if re.search(r"\b(review|audit|check)\b", s):
        return "review"
    if re.search(r"\b(add|implement|build|create|make|write|refactor|update|change|set ?up|install)\b", s):
        return "build"
    if "?" in s or re.match(r"^(what|how|why|can|could|do|does|is|are|should|which|where|when)\b", s):
        return "question"
    return "other"


def turns():
    out = []
    for f in ROOT.glob("*/*.jsonl"):  # top level only; subagent transcripts live one level deeper
        recs = []
        for line in f.open(errors="replace"):
            try:
                recs.append(json.loads(line))
            except ValueError:
                pass
        cur = None
        last_asst = ""
        for d in recs:
            if d.get("type") == "assistant" and not d.get("isSidechain"):
                txt = " ".join(b.get("text", "") for b in (d.get("message") or {}).get("content") or []
                               if isinstance(b, dict) and b.get("type") == "text")
                if txt.strip():
                    last_asst = txt
            p = prompt_text(d)
            if p is not None and "[Request interrupted by user" not in p:
                if cur:
                    out.append(cur)
                cur = {"project": f.parent.name, "start": ts(d["timestamp"]), "cat": category(p), "plen": len(p),
                       "text": p[:2000], "ctx": last_asst[-600:], "events": [], "tools": [], "dur_ms": None, "interrupted": False, "asks": False}
                continue
            if not cur:
                continue
            if p and "[Request interrupted by user" in p:
                cur["interrupted"] = True
            if d.get("subtype") == "turn_duration":  # one per agent stop; a task-notification or message can wake it again
                cur["dur_ms"] = (cur["dur_ms"] or 0) + (d.get("durationMs") or 0)
                cur["timers"] = cur.get("timers", 0) + 1
            if d.get("type") in ("assistant", "user") and "timestamp" in d and not d.get("isSidechain"):
                t = ts(d["timestamp"])
                cur["events"].append(t)
                if d["type"] == "assistant":
                    for b in (d.get("message") or {}).get("content") or []:
                        if isinstance(b, dict) and b.get("type") == "tool_use":
                            cur["tools"].append(t)
                            cur.setdefault("names", []).append((t, b.get("name")))
                            if b.get("name") == "AskUserQuestion":
                                cur["asks"] = True
        if cur:
            out.append(cur)
    res = []
    for t in out:
        if not t["events"] or t["interrupted"]:
            continue
        ev = sorted([t["start"]] + t["events"])
        t["dur"] = t["dur_ms"] / 1000 if t["dur_ms"] else ev[-1] - t["start"]
        t["gap"] = max(b - a for a, b in zip(ev, ev[1:]))
        t["tool_ts"] = [x - t["start"] for x in sorted(t["tools"])]
        if t["dur"] > 1:
            res.append(t)
    return sorted(res, key=lambda t: t["start"])


def q(xs, p):
    """Conformal rank ceil(p(n+1)), same as app/calibration.py."""
    xs = sorted(xs)
    return xs[min(math.ceil(p * (len(xs) + 1)), len(xs)) - 1]


def fmt(s):
    return f"{s:6.0f}s" if s < 120 else f"{s / 60:5.1f}m"


def evaluate(name, cal, test, key, min_n=20):
    """p90 per group on the calibration part, fallback to global; coverage and sharpness on the later test part."""
    groups = defaultdict(list)
    for t in cal:
        groups[key(t)].append(t["dur"])
    glob = q([t["dur"] for t in cal], 0.9)
    bound = lambda t: q(groups[key(t)], 0.9) if len(groups[key(t)]) >= min_n else glob
    b = [bound(t) for t in test]
    cov = sum(t["dur"] <= x for t, x in zip(test, b)) / len(test)
    ratio = st.median(x / t["dur"] for t, x in zip(test, b))
    print(f"  {name:28s} coverage {cov:5.1%}  median bound {fmt(st.median(b))}  median bound/actual {ratio:5.1f}x")


def main():
    A = turns()
    T = A if "--all" in sys.argv else [t for t in A if t["gap"] < LONG_GAP and not t["asks"]]  # drop turns that waited on the human
    d = [t["dur"] for t in T]
    day = lambda x: datetime.fromtimestamp(x).date()
    print(f"turns {len(T)} ({len(A) - len(T)} dropped as waiting on the human)  projects {len({t['project'] for t in T})}  "
          f"with turn_duration {sum(t['dur_ms'] is not None for t in T)}  dates {day(T[0]['start'])} to {day(T[-1]['start'])}")
    print(f"duration p10 {fmt(q(d, .1))} p50 {fmt(q(d, .5))} p90 {fmt(q(d, .9))} p99 {fmt(q(d, .99))}  "
          f"p90/p50 = {q(d, .9) / q(d, .5):.1f}x  longest {fmt(max(d))}")
    n = [len(t["tool_ts"]) for t in T]
    r = [t["dur"] / len(t["tool_ts"]) for t in T if len(t["tool_ts"]) >= 3]
    print(f"tool calls per turn p50 {q(n, .5)} p90 {q(n, .9)} ({q(n, .9) / max(q(n, .5), 1):.1f}x);  "
          f"seconds per tool call (turns with 3+, n={len(r)}) p50 {q(r, .5):.0f}s p90 {q(r, .9):.0f}s ({q(r, .9) / q(r, .5):.1f}x)")
    print(f"duration = sum of turn timers; turns with 2+ timers (agent woke again inside the turn): {sum(t.get('timers', 0) >= 2 for t in T)}")
    print("time left once running, all kept turns (greg audit's card table): E, share still running, left p50, left p90")
    for e in (30, 60, 120, 300, 600, 1200):
        left = [x - e for x in d if x > e]
        if len(left) >= 20:
            print(f"  E={fmt(e)}  {len(left) / len(d):4.0%}  left p50 {fmt(q(left, .5))}  left p90 {fmt(q(left, .9))}")

    print("\nby category (all data): n, p50, p90, p90/p50")
    by = defaultdict(list)
    for t in T:
        by[t["cat"]].append(t["dur"])
    for c, xs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        if len(xs) >= 10:
            print(f"  {c:10s} n={len(xs):4d}  p50 {fmt(q(xs, .5))}  p90 {fmt(q(xs, .9))}  {q(xs, .9) / q(xs, .5):5.1f}x")

    ld = [math.log(t["dur"]) for t in T]
    print(f"\ncorr(log duration, log prompt length) = {st.correlation([math.log(t['plen']) for t in T], ld):.2f}")
    print(f"corr(log duration, log #tool calls+1)  = {st.correlation([math.log(len(t['tool_ts']) + 1) for t in T], ld):.2f}"
          "  (not known up front: only an upper limit on what tool count could explain)")

    cut = int(len(T) * 0.7)
    cal, test = T[:cut], T[cut:]
    print(f"\nup-front 90% bound, fit on first 70% (n={len(cal)}), tested on the later 30% (n={len(test)}):")
    evaluate("no information", cal, test, lambda t: 0)
    evaluate("prompt category", cal, test, lambda t: t["cat"])
    evaluate("prompt length bucket", cal, test, lambda t: min(int(math.log2(t["plen"])), 12))
    evaluate("category x length", cal, test, lambda t: (t["cat"], t["plen"] > 300))
    evaluate("project", cal, test, lambda t: t["project"])

    print("\nmid-run: turn still running after E seconds -> time LEFT (fit on first 70%, coverage on last 30%)")
    for e in (0, 30, 60, 120, 300, 600, 1200):
        c = [t["dur"] - e for t in cal if t["dur"] > e]
        s = [t["dur"] - e for t in test if t["dur"] > e]
        if len(c) < 20 or len(s) < 10:
            continue
        b = q(c, 0.9)
        print(f"  E={fmt(e)}  still running {len(c) / len(cal):5.1%}  left p50 {fmt(q(c, .5))}  left p90 {fmt(b)}  "
              f"test coverage {sum(x <= b for x in s) / len(s):5.1%}")

    print("\nmid-run with tool calls so far (after 60s): time left p90 by tool calls done in the first 60s")
    grp = defaultdict(list)
    for t in T:
        if t["dur"] > 60:
            k = sum(x <= 60 for x in t["tool_ts"])
            grp["0-2" if k <= 2 else "3-6" if k <= 6 else "7+"].append(t["dur"] - 60)
    for k in ("0-2", "3-6", "7+"):
        if len(grp[k]) >= 10:
            print(f"  {k:4s} tools  n={len(grp[k]):4d}  left p50 {fmt(q(grp[k], .5))}  left p90 {fmt(q(grp[k], .9))}")


if __name__ == "__main__":
    main()
