"""HTTP API + SSE. Run: uv run uvicorn app.main:app --port 8000   (TMINUS_SIM=1 for simulated tools)"""
import asyncio
import json
import os
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import calibration, engine, timing

ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = ROOT / "runs"
CAPS = ROOT / "data" / "caps.json"
SIM = os.getenv("TMINUS_SIM") == "1"

if SIM:
    from . import sim
    TOOLS = sim.SimTools()
else:
    from .agents import Agents
    TOOLS = Agents()


def cal_and_cap(task=None):
    if SIM:
        return sim.cal_and_cap(task)
    try:
        cap = json.loads(CAPS.read_text())["subagent"]
    except (OSError, ValueError, KeyError):
        cap = 8  # ponytail: until the ramp test writes data/caps.json
    return calibration.table(), cap


def fallback_plan(task):
    angles = ["overview", "latest news", "key people", "financials", "products", "competitors"]
    return {"questions": [f"{task}: {a}" for a in angles], "min_level": "standard",
            "reason": "Planner was late; default plan of 6 questions at standard level.", "fallback": True}


LEVEL_REASON = {  # Oumi gives no text: when its level overrules the planner's, the planner's reason no longer fits
    "quick": "A lookup about one entity: one round of research is enough.",
    "standard": "Several entities or multi-step facts: needs a follow-up round and double-sourced facts.",
    "deep": "A decision someone will act on: needs follow-up, verification and a review pass.",
}


def level_call(p, o):
    """Who decided the depth: Oumi when it answered, else the planner, else the fallback default.
    The time verdict stays timing.decide on measured latencies."""
    if not o:
        return {**p, "level_by": "fallback" if p.get("fallback") else "planner", "level_conf": None}
    reason = p["reason"] if o["level"] == p["min_level"] else LEVEL_REASON[o["level"]]
    return {**p, "min_level": o["level"], "reason": reason, "level_by": "oumi", "level_conf": o["conf"]}


class Run:
    """In-memory event list + JSONL file + wake-up for SSE subscribers."""

    def __init__(self, rid, meta):
        self.id, self.meta, self.events, self.done = rid, meta, [], False
        self.changed = asyncio.Event()
        RUNS_DIR.mkdir(exist_ok=True)
        self.f = open(RUNS_DIR / f"{rid}.jsonl", "a") if rid else None
        self.emit("meta", **meta)

    def emit(self, type, **d):
        e = {"type": type, **d}
        self.events.append(e)
        if self.f:
            self.f.write(json.dumps(e) + "\n")
            self.f.flush()
        self.changed.set()
        self.changed = asyncio.Event()

    def finish(self):
        self.done = True
        self.emit("end")
        if self.f:
            self.f.close()


app = FastAPI()
RUNS: dict[str, Run] = {}
QUOTES: dict[str, dict] = {}
LIVE = Run("", {"channel": "live"})  # run_created notifications, not persisted


class QuoteReq(BaseModel):
    task: str
    minutes: float


class RunReq(BaseModel):
    quote_id: str
    deadline_s: float
    best_effort: bool = False


class FollowReq(BaseModel):
    task: str


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.post("/api/quote")
async def make_quote(body: QuoteReq):
    t0 = time.monotonic()
    # the planner writes the questions; Oumi, at the same time, says how deep the task needs to go
    p, o = await asyncio.gather(engine._bounded(TOOLS.plan(body.task), 9.0),  # quote has a 10 s hard cap
                                engine._bounded(TOOLS.level(body.task), 9.0))
    if not (p and p.get("questions") and p.get("min_level") in timing.LEVELS):
        p = fallback_plan(body.task)
    p = level_call(p, o or TOOLS.fake_level(body.task, p))
    cal, cap = cal_and_cap(body.task)
    q = timing.quote(len(p["questions"]), p["min_level"], cal, cap)
    deadline_s = body.minutes * 60
    qid = uuid.uuid4().hex[:8]
    QUOTES[qid] = {"task": body.task, **p, "quote": q}
    unmeasured = [] if SIM else [op for op in cal if op not in calibration.measured()]
    return {"quote_id": qid, "task": body.task, "deadline_s": deadline_s, **p, **q, "cap": cap,
            "decision": timing.decide(q, p["min_level"], deadline_s), "plan_s": round(time.monotonic() - t0, 2),
            "unmeasured": unmeasured, "sim": SIM}


def start_run(task, questions, deadline_s, auto=False, best_effort=False, level=None, parent=None):
    rid = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    cal, cap = cal_and_cap(task)
    meta = {"task": task, "deadline_s": deadline_s, "auto": auto, "best_effort": best_effort, "level": level,
            "parent": parent,
            "sim": SIM, "started_at": time.time(), "cal": cal, "cap": cap}
    run = RUNS[rid] = Run(rid, meta)

    async def go():
        try:
            await engine.run(task, questions, deadline_s, TOOLS, cal, cap, run.emit, level)
        except Exception as e:  # engine is not supposed to raise; never leave a run hanging
            run.emit("error", error=repr(e))
        finally:
            run.finish()

    asyncio.create_task(go())
    LIVE.emit("run_created", run_id=rid, task=task, auto=auto, deadline_s=deadline_s)
    return rid


@app.post("/api/runs")
async def create_run(body: RunReq):
    q = QUOTES.get(body.quote_id)
    if not q:
        raise HTTPException(404, "unknown quote")
    level = timing.decide(q["quote"], q["min_level"], body.deadline_s)
    if level is None and not body.best_effort:  # the refusal is enforced here, not only in the UI
        raise HTTPException(409, {"error": "not feasible", "minimum_s": q["quote"]["minimum_s"],
                                  "recommended_s": q["quote"]["recommended_s"]})
    return {"run_id": start_run(q["task"], q["questions"], body.deadline_s, best_effort=body.best_effort,
                                level=level)}


@app.post("/api/runs/{rid}/followup")
async def followup(rid: str, body: FollowReq):
    """Spend the time a delivered run handed back on something the user adds. Same hard end as the parent:
    the new run's deadline is whatever is left of the parent's, so it cannot run past it."""
    parent = RUNS.get(rid)
    if not parent:
        raise HTTPException(404, "unknown or finished-and-unloaded run")
    if not parent.done:
        raise HTTPException(409, "run still in progress")
    end = parent.meta["started_at"] + parent.meta["deadline_s"]
    p = await engine._bounded(TOOLS.plan(body.task), min(9.0, end - time.time())) or fallback_plan(body.task)
    cal, cap = cal_and_cap(body.task)
    q = timing.quote(len(p["questions"]), "quick", cal, cap)
    deadline_s = end - time.time()
    level = timing.decide(q, "quick", deadline_s)
    if level is None:
        raise HTTPException(409, f"not enough time left: {max(0.0, deadline_s):.0f} s left, "
                                 f"the shortest brief needs {q['minimum_s']:.0f} s")
    return {"run_id": start_run(body.task, p["questions"], deadline_s, level=level, parent=rid),
            "level": level, "deadline_s": round(deadline_s, 1)}


@app.post("/api/simulate_calendar")
async def simulate_calendar(body: QuoteReq):
    """Stand-in for the ICS watcher: a meeting starts in `minutes`, run best effort without asking."""
    p = await engine._bounded(TOOLS.plan(body.task), 9.0) or fallback_plan(body.task)
    return {"run_id": start_run(body.task, p["questions"], body.minutes * 60, auto=True, best_effort=True)}


def sse(gen):
    return StreamingResponse(gen, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def follow(run: Run):
    i = 0
    while True:
        while i < len(run.events):
            yield f"data: {json.dumps(run.events[i])}\n\n"
            i += 1
        if run.done:
            return
        waiter = run.changed
        try:
            await asyncio.wait_for(waiter.wait(), 15)
        except TimeoutError:
            yield ": ping\n\n"


def load_events(rid):
    path = RUNS_DIR / f"{rid}.jsonl"
    if "/" in rid or not path.exists():
        raise HTTPException(404, "unknown run")
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


@app.get("/api/runs/{rid}/events")
async def run_events(rid: str):
    if rid in RUNS:
        return sse(follow(RUNS[rid]))
    events = load_events(rid)

    async def dump():
        for e in events:
            yield f"data: {json.dumps(e)}\n\n"
    return sse(dump())


@app.get("/api/runs/{rid}/replay")
async def replay(rid: str, speed: float = 1.0):
    events = load_events(rid)

    async def timed():
        start = time.monotonic()
        for e in events:
            if "t" in e:
                await asyncio.sleep(max(0.0, e["t"] / speed - (time.monotonic() - start)))
            yield f"data: {json.dumps({**e, 'replay': True})}\n\n"
    return sse(timed())


@app.get("/api/live")
async def live():
    async def gen():
        i = len(LIVE.events)  # only new runs
        while True:
            while i < len(LIVE.events):
                yield f"data: {json.dumps(LIVE.events[i])}\n\n"
                i += 1
            try:
                await asyncio.wait_for(LIVE.changed.wait(), 15)
            except TimeoutError:
                yield ": ping\n\n"
    return sse(gen())


def summarize(events):
    meta = events[0] if events and events[0]["type"] == "meta" else {}
    d = next((e for e in events if e["type"] == "delivered"), None)
    ph = next((e for e in events if e["type"] == "phone"), None)
    stages = [{"stage": e["stage"], "est_s": e["est_s"], "actual_s": e["seconds"], "held": e.get("held")}
              for e in events if e["type"] == "stage_done"]
    return {"task": meta.get("task"), "deadline_s": meta.get("deadline_s"), "auto": meta.get("auto"),
            "sim": meta.get("sim"), "started_at": meta.get("started_at"),
            "delivered_t": d and d["t"], "kind": d and d["kind"], "stats": d and d["stats"],
            "parent": meta.get("parent"), "phone_ok": bool(ph and ph["ok"]),
            # on time = on the phone before zero, not just the internal delivered event
            "on_time": bool(d and ph and ph["ok"] and ph["t"] <= meta.get("deadline_s", 0)), "stages": stages}


@app.get("/api/runs")
def list_runs():
    out = []
    for p in sorted(RUNS_DIR.glob("*.jsonl"), reverse=True):
        if p.stem in RUNS and not RUNS[p.stem].done:
            continue
        r = {"id": p.stem, **summarize(load_events(p.stem))}
        if not r["sim"]:  # simulated runs are not real research: never listed
            out.append(r)
    return out


@app.get("/api/stats")
def stats():
    runs = [r for r in list_runs() if r["delivered_t"] is not None]
    stages = [s for r in runs for s in r["stages"]]
    return {"runs": len(runs), "on_time": sum(r["on_time"] for r in runs),
            # quote hit rate: stages that finished inside their estimate, of those given their full estimate
            "held": sum(s["held"] is True for s in stages), "held_of": sum(s["held"] is not None for s in stages),
            "stages": stages}


@app.get("/api/calibration")
def get_calibration():
    cal, cap = cal_and_cap()
    return {"sim": SIM, "cap": cap, "p90": cal, "summary": calibration.summary()}
