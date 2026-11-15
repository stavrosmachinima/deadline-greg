"""Terminal run. The clock starts when the command starts (planning counts).
  python -m app.cli "brief me on <company>" --minutes 3 [--best-effort]
Exit: 0 delivered on time, 1 late, 2 refused."""
import argparse
import asyncio
import time
import uuid

from . import engine, timing
from .main import SIM, TOOLS, Run, cal_and_cap, fallback_plan


def show(e):
    t = f"[{e.get('t', 0):6.1f}s]"
    match e["type"]:
        case "stage_started": print(t, "start", e["stage"], f"budget {e['budget_s']}s")
        case "stage_done": print(t, "done ", e["stage"], f"{e['seconds']}s (est {e['est_s']}s)")
        case "lead": print(t, "lead ", len(e["questions"]), "follow-ups")
        case "gate_hit": print(t, "GATE ", e["stage"], "dropped", e["dropped"])
        case "agent_status" if e["status"] == "failed": print(t, "agent failed:", e.get("error"))
        case "draft_ready": print(t, "draft", e["version"], "ready")
        case "phone": print(t, "phone", "sent" if e["ok"] else "NOT sent")


async def main(task, minutes, best_effort=False):
    t0 = time.monotonic()
    p = await engine._bounded(TOOLS.plan(task), 9.0)
    if not (p and p.get("questions") and p.get("min_level") in timing.LEVELS):
        p = fallback_plan(task)
    cal, cap = cal_and_cap(task)
    q = timing.quote(len(p["questions"]), p["min_level"], cal, cap)
    deadline_s = minutes * 60 - (time.monotonic() - t0)
    level = timing.decide(q, p["min_level"], deadline_s)
    print(f"{'SIMULATED ' if SIM else ''}plan: {len(p['questions'])} questions, needs {p['min_level']} ({p['reason']})")
    print(f"quote: minimum {q['minimum_s']:.0f}s, recommended {q['recommended_s']:.0f}s, "
          f"you have {deadline_s:.0f}s -> {level or 'NOT FEASIBLE'}  (cap {cap})")
    if level is None and not best_effort:
        print("Refused up front; clock not spent. Ask for at least the minimum, or pass --best-effort.")
        return 2
    rid = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    run = Run(rid, {"task": task, "deadline_s": deadline_s, "auto": False, "best_effort": level is None,
                    "sim": SIM, "started_at": time.time(), "cal": cal, "cap": cap, "source": "cli"})

    def emit(type, **d):
        run.emit(type, **d)
        show({"type": type, **d})

    out = await engine.run(task, p["questions"], deadline_s, TOOLS, cal, cap, emit, level)
    run.finish()
    wall = time.monotonic() - t0
    print("\n" + (out["brief_md"] or "(no brief)") + "\n")
    print(f"{out['kind']} at level {out['level']}: {out['agents']} agents, {out['verified_facts']}/{out['facts']} "
          f"facts verified, wall {wall:.1f}s of {minutes * 60:.0f}s, T-minus {minutes * 60 - wall:.1f}s  run {rid}")
    return 0 if wall <= minutes * 60 else 1


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("task")
    a.add_argument("--minutes", type=float, required=True)
    a.add_argument("--best-effort", action="store_true")
    args = a.parse_args()
    raise SystemExit(asyncio.run(main(args.task, args.minutes, args.best_effort)))
