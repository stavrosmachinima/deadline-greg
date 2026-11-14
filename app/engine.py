"""Run pipeline with backward gates. Delivery is guaranteed by code, not by the model.

Events (emit(type, t=<elapsed s>, **data)), also the UI/SSE contract:
  run_started    deadline_s, questions, cap
  stage_decision stage, remaining
  stage_started  stage, budget_s
  agent_status   id, round, q, status (queued|running|done|failed|cancelled), n_facts?, seconds?
  lead           questions
  gate_hit       stage, dropped
  verify_result  fact, verified, url?
  draft_ready    version, md
  brief_ready    kind (synth|revised), md
  stage_done     stage, seconds, est_s, held (true: done inside est_s, nothing cut | false | null: started with < est_s)
  delivered      kind (revised|synth|draft|cards), md, t_minus, stats
  phone          ok
"""
import asyncio
import itertools

from . import timing
from .timing import SAFETY, VERIFY_CLAIMS, next_stage, stage_cost, tail_s

SLACK = 0.05  # s of event-loop overhead between stages: a stage given est - SLACK still got its estimate
STRAGGLER = 1.0  # cut a stage at its budgeted cost (p90 x 1.2): later than that eats time the quote gave the next stage


async def _bounded(coro, timeout):
    """Await with a hard timeout. Any error or timeout -> None. No retries, no sleeps."""
    try:
        return await asyncio.wait_for(coro, max(0.0, timeout))
    except Exception:
        return None


def cards_md(task, facts):
    lines = [f"# Brief: {task}", "", "_Fallback: raw research findings, not synthesized._", ""]
    for f in facts:
        mark = " (verified)" if f.get("verified") else ""
        lines.append(f"- {f['fact']} [source]({f['url']}){mark}")
    if not facts:
        lines.append("- No research finished before the deadline.")
    return "\n".join(lines)


def level_reached(st):
    if st["rounds"] >= 3 and st["verified"] and st["reviewed"]:
        return "deep"
    if st["rounds"] >= 2 and st["verified"]:
        return "standard"
    return "quick"


async def run(task, questions, deadline_s, tools, cal, cap, emit):
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    end = t0 + deadline_s
    n_q = len(questions)

    def rem():
        return end - loop.time()

    def ev(type, **d):
        emit(type, t=round(loop.time() - t0, 3), **d)

    st = dict(rounds=0, verified=False, synthesized=False, reviewed=False, exhausted=False)
    facts, briefs, draft = [], {}, {}
    sem = asyncio.Semaphore(cap)
    ids = itertools.count()
    counts = {"agents": 0, "dropped": 0}
    bg = set()
    ev("run_started", deadline_s=deadline_s, questions=questions, cap=cap)

    def cut_at(stage, est):
        """Stage deadline: the backward gate, or the straggler cutoff if earlier."""
        return min(end - tail_s(st, cal, deadline_s), loop.time() + STRAGGLER * est)

    async def agent(aid, rnd, q):
        ev("agent_status", id=aid, round=rnd, q=q, status="queued")
        try:
            async with sem:
                ev("agent_status", id=aid, round=rnd, q=q, status="running")
                ts = loop.time()
                got = await tools.subagent(q)
        except asyncio.CancelledError:
            ev("agent_status", id=aid, round=rnd, q=q, status="cancelled")
            raise
        except Exception as e:
            ev("agent_status", id=aid, round=rnd, q=q, status="failed", error=type(e).__name__)
            counts["dropped"] += 1
            return
        got = [dict(f, q=q, round=rnd) for f in got or []]
        facts.extend(got)  # kept as they land, so a cancelled round keeps what finished
        ev("agent_status", id=aid, round=rnd, q=q, status="done", n_facts=len(got),
           seconds=round(loop.time() - ts, 2))

    async def wait_all(coros, until, stage):
        tasks = [asyncio.create_task(c) for c in coros]
        if not tasks:
            return
        _, pending = await asyncio.wait(tasks, timeout=max(0.0, until - loop.time()))
        for p in pending:
            p.cancel()
        if pending:
            counts["dropped"] += len(pending) if stage.startswith("round") else 0
            ev("gate_hit", stage=stage, dropped=len(pending))
        await asyncio.gather(*pending, return_exceptions=True)
        return bool(pending)

    async def make_draft(version, snapshot):
        md = await _bounded(tools.draft(task, snapshot), 1e9)  # bounded by cancellation at deliver
        if md and version > draft.get("version", 0):
            draft.update(version=version, md=md)
            ev("draft_ready", version=version, md=md)

    while (stage := next_stage(rem(), st, n_q, cal, cap, deadline_s)) != "deliver":
        ev("stage_decision", stage=stage, remaining=round(rem(), 2))
        ts, label = loop.time(), stage
        if stage == "round":
            label = f"round{st['rounds'] + 1}"
            name = "round1" if st["rounds"] == 0 else "round"
            est = stage_cost(name, n_q, cal, cap)
            until = cut_at(name, est)
            ev("stage_started", stage=label, budget_s=round(until - loop.time(), 2))
            qs = questions
            if st["rounds"]:
                qs = await _bounded(tools.lead(task, facts), min(until, loop.time() + STRAGGLER * cal["lead"] * SAFETY) - loop.time())
                if not qs:
                    st["exhausted"] = True
                    continue
                qs = qs[:n_q]
                ev("lead", questions=qs)
            counts["agents"] += len(qs)
            cut = await wait_all([agent(next(ids), st["rounds"] + 1, q) for q in qs], until, f"round{st['rounds'] + 1}")
            st["rounds"] += 1
            t = asyncio.create_task(make_draft(st["rounds"], list(facts)))
            bg.add(t)
        elif stage == "verify":
            est = stage_cost("verify", n_q, cal, cap)
            until = cut_at("verify", est)
            ev("stage_started", stage="verify", budget_s=round(until - loop.time(), 2))
            seen, claims = set(), []
            for f in facts:  # first fact per question first: those are the headline facts
                if f["q"] not in seen:
                    seen.add(f["q"])
                    claims.append(f)
            claims += [f for f in facts if f not in claims]
            claims = claims[:VERIFY_CLAIMS]

            async def check(f):
                async with sem:
                    r = await tools.verify(f)
                if r and r.get("verified"):
                    f["verified"], f["url2"] = True, r.get("url")
                ev("verify_result", fact=f["fact"], verified=bool(f.get("verified")), url=f.get("url2"))

            cut = await wait_all([check(f) for f in claims], until, "verify")
            st["verified"] = True
        elif stage == "synth":
            est = stage_cost("synth", n_q, cal, cap)
            until = end - tail_s({**st, "synthesized": True}, cal, deadline_s)
            ev("stage_started", stage="synth", budget_s=round(until - loop.time(), 2))
            md = await _bounded(tools.synth(task, facts), until - loop.time())
            if md:
                briefs["synth"] = md
                ev("brief_ready", kind="synth", md=md)
            st["synthesized"] = True
            cut = "synth" not in briefs  # timed out or both providers failed
        elif stage == "review":
            est = stage_cost("review", n_q, cal, cap)
            until = end - tail_s(st, cal, deadline_s)
            st["reviewed"] = True
            if "synth" not in briefs:
                continue
            ev("stage_started", stage="review", budget_s=round(until - loop.time(), 2))
            notes = await _bounded(tools.critique(task, briefs["synth"]), until - loop.time())
            if notes:
                md = await _bounded(tools.revise(task, briefs["synth"], notes), until - loop.time())
                if md:
                    briefs["revised"] = md
                    ev("brief_ready", kind="revised", md=md)
            cut = "revised" not in briefs
        secs = loop.time() - ts
        ok = not cut and secs <= est
        # a stage squeezed below its estimate (mandatory stage, run behind or best effort) did not test it
        held = ok if ok or until - ts >= est - SLACK else None
        ev("stage_done", stage=label, seconds=round(secs, 2), est_s=round(est, 2), held=held)

    for t in bg:
        t.cancel()
    if "revised" in briefs:
        kind, md = "revised", briefs["revised"]
    elif "synth" in briefs:
        kind, md = "synth", briefs["synth"]
    elif draft:
        kind, md = "draft", draft["md"]
    else:
        kind, md = "cards", cards_md(task, facts)
    t_minus = rem()
    stats = dict(level=level_reached(st), rounds=st["rounds"], verified=st["verified"],
                 reviewed=st["reviewed"] and "revised" in briefs, agents=counts["agents"],
                 dropped=counts["dropped"], facts=len(facts),
                 verified_facts=sum(1 for f in facts if f.get("verified")),
                 used_s=round(deadline_s - t_minus, 1), t_minus=round(t_minus, 1))
    ev("delivered", kind=kind, md=md, t_minus=round(t_minus, 2), stats=stats)
    ok = await _bounded(tools.phone(md, stats), rem())
    ev("phone", ok=bool(ok))
    return dict(stats, kind=kind, brief_md=md, fact_list=facts)
