"""Simulated tools: realistic random latencies, fake content. For UI work and offline rehearsal only.
Every brief says SIMULATED; the UI shows a banner. Never present these numbers as real."""
import asyncio
import random

from . import scenarios

# p90 of the delays below, so sim quotes match sim runs
CAL = {"plan": 2.0, "subagent": 11.0, "lead": 3.5, "verify": 5.5, "synth": 7.5,
       "critique": 3.5, "revise": 5.5, "draft": 4.5, "deliver": 0.5}
CAP = 32


def cal_and_cap(task=None):
    return (scenarios.CAL, scenarios.CAP) if scenarios.match(task) else (CAL, CAP)
ANGLES = ["overview and what they do", "latest news (last 90 days)", "leadership and key people",
          "financials and funding", "products and pricing", "customers and partners",
          "competitors and positioning", "risks, controversies and open questions"]


async def _wait(lo, hi):
    await asyncio.sleep(random.uniform(lo, hi))


class SimTools:
    sim = True

    async def plan(self, task):
        if s := scenarios.match(task):
            await scenarios.wait("plan")
            return s.plan()
        await _wait(0.8, 2.0)
        t = task.lower()
        if any(w in t for w in ("recommend", "should we", "decide", "which one")):
            lv, why = "deep", "A recommendation someone will act on needs follow-up, verification and review."
        elif any(w in t for w in ("compare", " vs ", "versus", "top ")):
            lv, why = "standard", "A comparison across several entities needs a follow-up round and double-sourced facts."
        else:
            lv, why = "quick", "Single-entity lookup: one round of parallel research is enough."
        return {"questions": [f"{task}: {a}" for a in ANGLES], "min_level": lv, "reason": why}

    async def level(self, task):
        return None  # no Oumi in simulation: the planner's level stands

    def fake_level(self, task, plan):
        return None

    async def subagent(self, q):
        if q in scenarios.FACTS:
            return await scenarios.subagent(q)
        if random.random() < 0.05:
            await asyncio.sleep(1e9)  # simulated hung page
        if random.random() < 0.05:
            raise RuntimeError("simulated 429")
        await _wait(3.0, 12.0)
        n = random.randint(1, 3)
        return [{"fact": f"[SIMULATED] finding {i + 1} on {q.split(': ', 1)[-1]}",
                 "url": f"https://example.com/{abs(hash(q)) % 9999}/{i}"} for i in range(n)]

    async def lead(self, task, facts):
        if s := scenarios.match(task):
            await scenarios.wait("lead")
            return s.lead(facts)
        await _wait(1.5, 4.0)
        return [f"{task}: follow-up on gap {i + 1}" for i in range(random.randint(3, 6))]

    async def verify(self, fact):
        if fact["fact"] in scenarios.CONFIRM:
            return await scenarios.verify(fact)
        await _wait(2.0, 6.0)
        return {"verified": random.random() < 0.7, "url": "https://example.org/second-source"}

    async def _brief(self, task, facts, label):
        lines = [f"# {task}", "", f"_[SIMULATED {label}]_", "", "**Bottom line:** simulated summary.", "",
                 "## Key facts"]
        lines += [f"- {f['fact']} [source]({f['url']})" + (" ✓" if f.get("verified") else "") for f in facts[:10]]
        lines += ["", "## Risks and unknowns", "- simulated", "", "## Talking points",
                  "1. simulated", "2. simulated", "3. simulated"]
        return "\n".join(lines)

    async def synth(self, task, facts):
        if s := scenarios.match(task):
            await scenarios.wait("synth")
            return s.brief(facts, s.bottom)
        await _wait(4.0, 8.0)
        return await self._brief(task, facts, "synthesized brief")

    async def critique(self, task, brief):
        if scenarios.match(task):
            await scenarios.wait("critique")
            return "Make the bottom line actionable for the meeting."
        await _wait(1.5, 4.0)
        return "simulated critique"

    async def revise(self, task, brief, notes):
        if scenarios.match(task):
            await scenarios.wait("revise")
            return brief
        await _wait(3.0, 6.0)
        return brief.replace("synthesized brief", "reviewed brief")

    async def draft(self, task, facts):
        if s := scenarios.match(task):
            await scenarios.wait("draft")
            return s.brief(facts, s.bottom_draft)
        await _wait(2.0, 5.0)
        return await self._brief(task, facts, "insurance draft")

    async def phone(self, md, stats):
        if scenarios.TAG in md:
            await scenarios.wait("deliver")
            return await scenarios.phone(md, stats)
        await _wait(0.1, 0.5)
        return True
