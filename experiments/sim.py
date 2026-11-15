"""Review harness: drives the REAL app.engine / app.timing / app.calibration under a virtual clock.
Imports production code read-only; calibration disk writes are stubbed out. Latency model is an ASSUMPTION
(lognormal, true p90 = calibration.DEFAULTS), swept over tail weight sigma."""
import asyncio
import math
import random
import statistics as S
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from app import calibration, engine, timing  # noqa: E402


class _NoPath:  # never write data/calibration.json from the harness
    class parent:
        @staticmethod
        def mkdir(**k):
            pass

    @staticmethod
    def write_text(s):
        pass


calibration.PATH = _NoPath
TRUE_P90 = dict(calibration.DEFAULTS)
Z90 = 1.2815515655


class VLoop(asyncio.SelectorEventLoop):
    """Virtual time: a blocking select(timeout) becomes an instant clock jump."""

    def __init__(self):
        super().__init__()
        self._vt = 0.0
        orig = self._selector.select

        def select(timeout=None):
            if timeout and timeout > 0:
                self._vt += timeout
            return orig(0)

        self._selector.select = select

    def time(self):
        return self._vt


class Tools:
    sim = True

    def __init__(self, rng, cal, sigma=0.5, rho=0.0, p_hang=0.0, p_err=0.0, mode="success", lag=0.0,
                 replicas=1, rho_rep=0.0, hang_ops=(), facts_per=3):
        self.rng, self.cal, self.sigma, self.rho = rng, cal, sigma, rho
        self.p_hang, self.p_err, self.mode, self.lag = p_hang, p_err, mode, lag
        self.replicas, self.rho_rep, self.hang_ops, self.facts_per = replicas, rho_rep, set(hang_ops), facts_per
        self.zrun = rng.gauss(0, 1)  # run-level common factor (network / provider state)
        self.k = 0

    def _dur(self, op, zq):
        zi = math.sqrt(self.rho_rep) * zq + math.sqrt(1 - self.rho_rep) * self.rng.gauss(0, 1)
        z = math.sqrt(self.rho) * self.zrun + math.sqrt(1 - self.rho) * zi
        return TRUE_P90[op] / math.exp(Z90 * self.sigma) * math.exp(self.sigma * z)

    async def _raw(self, op, zq):
        if op in self.hang_ops or self.rng.random() < self.p_hang:
            await asyncio.sleep(1e9)
        if self.rng.random() < self.p_err:
            raise RuntimeError("429")
        await asyncio.sleep(self._dur(op, zq))

    async def _op(self, op, value):
        loop = asyncio.get_running_loop()
        t = loop.time()
        n = self.replicas if op in ("subagent", "verify") else 1
        zq = self.rng.gauss(0, 1)
        try:
            if n == 1:
                await self._raw(op, zq)
            else:  # race n replicas, first success wins
                ts = [asyncio.ensure_future(self._raw(op, zq)) for _ in range(n)]
                try:
                    err = None
                    for f in asyncio.as_completed(ts):
                        try:
                            await f
                            err = None
                            break
                        except RuntimeError as e:
                            err = e
                    if err:
                        raise err
                finally:
                    for x in ts:
                        x.cancel()
        except asyncio.CancelledError:
            if self.mode == "censored" and op != "draft":
                calibration.record(op, loop.time() - t)  # lower bound: "took at least this long"
            if self.lag:
                await asyncio.sleep(self.lag)  # slow cleanup on cancel
            raise
        calibration.record(op, loop.time() - t)  # success only: same semantics as agents.timed
        return value

    async def subagent(self, q):
        self.k += 1
        return await self._op("subagent", [{"fact": f"f{self.k}.{i}", "url": f"http://x/{self.k}/{i}"}
                                           for i in range(self.facts_per)])

    async def lead(self, task, facts):
        return await self._op("lead", [f"fu{i}" for i in range(64)])

    async def verify(self, fact):
        return await self._op("verify", {"verified": self.rng.random() < 0.7, "url": "http://y"})

    async def synth(self, task, facts):
        return await self._op("synth", "# synth")

    async def critique(self, task, brief):
        return await self._op("critique", "notes")

    async def revise(self, task, brief, notes):
        return await self._op("revise", "# revised")

    async def draft(self, task, facts):
        return await self._op("draft", "# draft")

    async def phone(self, md, stats):
        return await self._op("deliver", True)


def one(rng, level="deep", n_q=8, cap=8, D=None, cal=None, **kw):
    cal = cal or calibration.table()
    quote = timing.quote(n_q, level, cal, cap)["per_level_s"][level]
    D = D or quote
    ev = []
    tools = Tools(rng, cal, **kw)
    loop = VLoop()
    try:
        out = loop.run_until_complete(engine.run("t", [f"q{i}" for i in range(n_q)], D, tools, cal, cap,
                                                 lambda type, **d: ev.append({"type": type, **d})))

        async def drain():
            rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            await asyncio.gather(*rest, return_exceptions=True)

        loop.run_until_complete(drain())
    finally:
        loop.close()
    dl = next(e for e in ev if e["type"] == "delivered")
    ph = next(e for e in ev if e["type"] == "phone")
    rounds = {}
    for e in ev:
        if e["type"] == "agent_status" and e["status"] in ("done", "failed", "cancelled"):
            r = rounds.setdefault(e["round"], [0, 0])
            r[0] += e["status"] == "done"
            r[1] += 1
    return dict(out=out, ev=ev, D=D, cal=cal, quote=quote, t=dl["t"], phone_t=ph["t"], phone_ok=ph["ok"],
                rounds=rounds, stages={e["stage"]: e for e in ev if e["type"] == "stage_done"})


def pctl(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def mean(xs):
    xs = list(xs)
    return S.fmean(xs) if xs else float("nan")


def drop_rate(runs):
    done = sum(r[0] for x in runs for r in x["rounds"].values())
    tot = sum(r[1] for x in runs for r in x["rounds"].values())
    return 1 - done / tot


def round_full(runs):
    rs = [r for x in runs for r in x["rounds"].values()]
    return mean(r[0] == r[1] for r in rs)


# ---------------------------------------------------------------- E3: calibration feedback loop
def e3(n_runs=400, seeds=5):
    print("E3 calibration feedback: quotes at D=quote(deep), n_q=8, cap=8; true subagent p90 = 25.0 s")
    print("   (est = table()['subagent']; nominal cut = 1.2 x est; drop = agents cancelled at the cut)")
    hdr = f"{'sigma':>5} {'p_hang':>6} {'mode':>9} | {'runs 1-5':>20} | {'runs 21-100':>20} | {'runs 201-400':>20} | deep-quote sd"
    print(hdr)
    for sigma in (0.3, 0.5, 0.8):
        for p_hang in (0.0, 0.03):
            for mode in ("success", "censored"):
                agg = {k: [] for k in ("a", "b", "c")}
                qsd = []
                for seed in range(seeds):
                    rng = random.Random(1000 * seed + 7)
                    calibration._samples = {}
                    runs = [one(rng, sigma=sigma, p_hang=p_hang, mode=mode) for _ in range(n_runs)]
                    for k, sl in (("a", slice(0, 5)), ("b", slice(20, 100)), ("c", slice(200, 400))):
                        agg[k].append((mean(x["cal"]["subagent"] for x in runs[sl]), drop_rate(runs[sl]),
                                       mean(x["quote"] for x in runs[sl]),
                                       mean(x["out"]["level"] == "deep" for x in runs[sl])))
                    qs = [x["quote"] for x in runs[200:]]
                    qsd.append(S.pstdev(qs) / S.fmean(qs))
                cells = []
                for k in ("a", "b", "c"):
                    est, dr, q, lv = (mean(v[i] for v in agg[k]) for i in range(4))
                    cells.append(f"est {est:5.1f} drop {dr * 100:4.1f}% q{q:4.0f}")
                print(f"{sigma:5.1f} {p_hang:6.2f} {mode:>9} | " + " | ".join(cells) + f" | {mean(qsd) * 100:4.1f}%"
                      + f"  deep-reached {mean(v[3] for v in agg['c']) * 100:4.0f}%")


# ---------------------------------------------------------------- E4: what a quote actually buys
def e4(n=1500):
    print("\nE4 at D=quote, calibration frozen at the TRUE p90s (best case: no estimation error)")
    print(f"{'sigma':>5} {'rho':>4} {'lvl':>8} | on-time  used/D p50 [p10,p90] | agent drop | round all-done | "
          f"runs losing >=half a round | level==quoted | kind!=best")
    for sigma in (0.3, 0.5, 0.8):
        for rho in (0.0, 0.5):
            for lvl in ("quick", "standard", "deep"):
                rng = random.Random(42)
                calibration._samples = {}
                cal = dict(TRUE_P90)
                runs = [one(rng, level=lvl, cal=cal, sigma=sigma, rho=rho) for _ in range(n)]
                used = [x["t"] / x["D"] for x in runs]
                bad = mean(any(r[0] <= r[1] / 2 for r in x["rounds"].values()) for x in runs)
                best = {"quick": "synth", "standard": "synth", "deep": "revised"}[lvl]
                print(f"{sigma:5.1f} {rho:4.1f} {lvl:>8} | {mean(x['t'] <= x['D'] for x in runs) * 100:5.1f}%  "
                      f"{pctl(used, .5):.2f} [{pctl(used, .1):.2f},{pctl(used, .9):.2f}]      | "
                      f"{drop_rate(runs) * 100:5.1f}%     | {round_full(runs) * 100:5.1f}%         | "
                      f"{bad * 100:5.1f}%                     | {mean(x['out']['level'] == lvl for x in runs) * 100:5.1f}%"
                      f"        | {mean(x['out']['kind'] != best for x in runs) * 100:4.1f}%")


# ---------------------------------------------------------------- E2: cancellation latency
def e2(n=200):
    print("\nE2 cancellation latency: synth hangs, cut at its gate; each cancelled op takes `lag` s to unwind.")
    print("   reserve = 5 s, deliver budget = 2 x 1.2 = 2.4 s  ->  margin after the synth gate = 7.4 s")
    print(f"{'lag':>5} | delivered-event late | max lateness | phone ok")
    for lag in (0, 2, 5, 7, 8, 10, 15):
        rng = random.Random(3)
        calibration._samples = {}
        cal = dict(TRUE_P90)
        runs = [one(rng, level="standard", cal=cal, sigma=0.5, lag=lag, hang_ops=("synth",)) for _ in range(n)]
        late = [x["t"] - x["D"] for x in runs]
        print(f"{lag:5.0f} | {mean(v > 0 for v in late) * 100:5.1f}%               | {max(late):+6.2f} s     | "
              f"{mean(x['phone_ok'] for x in runs) * 100:5.1f}%   kind={sorted({x['out']['kind'] for x in runs})}")


# ---------------------------------------------------------------- E5: racing every sub-agent
def e5(n=1500):
    print("\nE5 replicate sub-agent and verify calls (first wins). Calibration = true p90 of the op AS RUN")
    print(f"{'sigma':>5} {'p_hang':>6} {'replicas':>8} {'rho_rep':>7} | sub p90 | deep quote | agent drop | "
          f"round all-done | used/D p50")
    for sigma in (0.5, 0.8):
        for p_hang in (0.0, 0.03):
            for reps, rr in ((1, 0.0), (2, 0.0), (2, 0.5), (2, 0.9)):
                rng = random.Random(11)
                cal = dict(TRUE_P90)
                # p90 of min of `reps` correlated lognormals, by Monte Carlo (what a clean calibration would measure)
                for op in ("subagent", "verify"):
                    xs = []
                    for _ in range(40000):
                        zq = rng.gauss(0, 1)
                        xs.append(min(math.exp(sigma * (math.sqrt(rr) * zq + math.sqrt(1 - rr) * rng.gauss(0, 1)))
                                      for _ in range(reps)))
                    cal[op] = TRUE_P90[op] / math.exp(Z90 * sigma) * pctl(xs, 0.9)
                calibration._samples = {}
                runs = [one(rng, level="deep", cal=cal, sigma=sigma, p_hang=p_hang, replicas=reps, rho_rep=rr)
                        for _ in range(n)]
                print(f"{sigma:5.1f} {p_hang:6.2f} {reps:8d} {rr:7.1f} | {cal['subagent']:6.1f}  | "
                      f"{runs[0]['quote']:6.0f} s   | {drop_rate(runs) * 100:5.1f}%     | "
                      f"{round_full(runs) * 100:5.1f}%         | {pctl([x['t'] / x['D'] for x in runs], .5):.2f}")


# ---------------------------------------------------------------- E6: what each extra second buys
def e6(n=400):
    print("\nE6 deadline sweep (true-p90 calibration, sigma=0.5, n_q=8, cap=8): what extra time buys")
    cal = dict(TRUE_P90)
    q = timing.quote(8, "quick", cal, 8)["per_level_s"]
    print("   quotes:", q)
    print(f"{'D':>5} | rounds | verified | reviewed | facts | unused s (mean) | unused %")
    for D in range(int(q["quick"]), int(q["deep"]) + 61, 15):
        rng = random.Random(5)
        calibration._samples = {}
        runs = [one(rng, level="quick", cal=cal, D=float(D), sigma=0.5) for _ in range(n)]
        print(f"{D:5d} | {mean(x['out']['rounds'] for x in runs):5.2f}  | {mean(x['out']['verified'] for x in runs):7.2f}  | "
              f"{mean(x['out']['reviewed'] for x in runs):7.2f}  | {mean(x['out']['facts'] for x in runs):5.1f} | "
              f"{mean(x['D'] - x['t'] for x in runs):7.1f}         | {mean(1 - x['t'] / x['D'] for x in runs) * 100:5.1f}%")


if __name__ == "__main__":
    which = sys.argv[1:] or ["e3", "e4", "e2", "e5", "e6"]
    for w in which:
        globals()[w]()
