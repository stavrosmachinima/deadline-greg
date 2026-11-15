"""E4 with corrected metrics: level >= quoted, synth lost, label overstatement, rounds short of quoted."""
import random, sys
import sim
from sim import one, mean, pctl, drop_rate, round_full, TRUE_P90, calibration
LV = ["quick", "standard", "deep"]
NEED = {"quick": 1, "standard": 2, "deep": 3}
print("E4b at D=quote, calibration frozen at TRUE p90s (best case), n_q=8 cap=8, 1500 runs/row")
print(f"{'sigma':>5} {'rho':>4} {'lvl':>8} | used/D p50 [p10,p90] | agent drop | round all-done | >=half a round lost | "
      f"label>=quoted | rounds<quoted | synth lost | 'deep' label w/o review | verify ran, 0 verified")
for sigma in (0.3, 0.5, 0.8):
    for rho in (0.0, 0.5):
        for lvl in LV:
            rng = random.Random(42)
            calibration._samples = {}
            runs = [one(rng, level=lvl, cal=dict(TRUE_P90), sigma=sigma, rho=rho) for _ in range(1500)]
            used = [x["t"] / x["D"] for x in runs]
            o = [x["out"] for x in runs]
            print(f"{sigma:5.1f} {rho:4.1f} {lvl:>8} | {pctl(used, .5):.2f} [{pctl(used, .1):.2f},{pctl(used, .9):.2f}]     | "
                  f"{drop_rate(runs) * 100:5.1f}%     | {round_full(runs) * 100:5.1f}%         | "
                  f"{mean(any(r[0] <= r[1] / 2 for r in x['rounds'].values()) for x in runs) * 100:5.1f}%              | "
                  f"{mean(LV.index(y['level']) >= LV.index(lvl) for y in o) * 100:5.1f}%       | "
                  f"{mean(y['rounds'] < NEED[lvl] for y in o) * 100:5.1f}%        | "
                  f"{mean(y['kind'] in ('draft', 'cards') for y in o) * 100:4.1f}%      | "
                  f"{mean(y['level'] == 'deep' and not y['reviewed'] for y in o) * 100:4.1f}%                   | "
                  f"{mean(y['verified'] and y['verified_facts'] == 0 for y in o) * 100:4.1f}%")
