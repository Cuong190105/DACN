#!/usr/bin/env python3
"""Monte Carlo simulation of rejudging policies on the pilot data (bootstrap from the recorded runs of each pair).

  python3 simulate_rejudge.py r_pilot.jsonl

Setting: TL = r * median(pair, configuration), r in {0.90, 0.95, 1.05, 1.10}; the correct verdict is TLE for r < 1
and AC for r > 1. Measure = cpu time. For each policy we report the error rate P(verdict != correct), the
disagreement rho = 2p(1-p) and the mean number of runs.

Policies
  single      one run
  median3/5   k runs, verdict by the median
  adaptive    one run; if it lies within TL*(1 +- delta), up to `kmax` runs in total, verdict by the median.
              delta = 2 * (pooled CV of that language and configuration), estimated from the other pairs
              (leave-one-pair-out, so the policy does not peek at the pair it is judging).
  pl1-rerun   (B only) one run; if it is TLE and PL1 was active (>= 50% of samples), one rerun drawn from the
              PL1-free runs of the pair (i.e. after a cool-down / pause); verdict from the rerun.
              Its correct verdict is defined w.r.t. the PL1-free median (the machine at its intended speed).
"""
import json, random, statistics as st, sys
from collections import defaultdict

RS = (0.90, 0.95, 1.05, 1.10)
SIMS = 4000
rng = random.Random(1)
cv = lambda xs: st.stdev(xs) / st.mean(xs)

def judge(policy, runs, tl, delta, kmax=5):
    """Returns (verdict_is_TLE, runs_used). `runs` = list of (time, pl1_frac)."""
    draw = lambda: rng.choice(runs)
    if policy == "single": return draw()[0] > tl, 1
    if policy in ("median3", "median5"):
        k = int(policy[-1]); return st.median(draw()[0] for _ in range(k)) > tl, k
    if policy == "adaptive":
        xs = [draw()[0]]
        if abs(xs[0] / tl - 1) <= delta:
            xs += [draw()[0] for _ in range(kmax - 1)]
        return st.median(xs) > tl, len(xs)
    raise ValueError(policy)

def main(path):
    rows = [json.loads(l) for l in open(path) if l.strip()]
    rows = [r for r in rows if "error" not in r and not r.get("fail") and r.get("correct") is not False]
    cells = defaultdict(list)
    for r in rows:
        cells[(r["sub"], r["test"], r["segment"])].append((r["iso_time_ms"], r["during"].get("limit_frac", {}).get("PL1", 0)))
    lang = lambda sub: sub.split("_")[1]
    pairs = sorted({(s, t) for s, t, _ in cells})

    def delta_for(pair, cfg):   # leave-one-pair-out pooled CV of the same language and configuration
        cvs = [cv([x for x, _ in cells[(*p, cfg)]]) for p in pairs if p != pair and lang(p[0]) == lang(pair[0])]
        return 2 * st.median(cvs)

    print(f"{'cfg':3s} {'policy':10s} " + " ".join(f"{'err@'+str(r):>9s}" for r in RS) + f" {'mean err':>9s} {'rho@0.95':>9s} {'rho@1.05':>9s} {'runs':>6s}")
    for cfg in "BN":
        for pol in ("single", "median3", "median5", "adaptive"):
            err = {r: [] for r in RS}; rho = {r: [] for r in RS}; nr = []
            for p in pairs:
                runs = cells[(*p, cfg)]; m = st.median(x for x, _ in runs); d = delta_for(p, cfg)
                for r in RS:
                    tl = r * m; v = [judge(pol, runs, tl, d) for _ in range(SIMS // 10)]
                    ptle = sum(a for a, _ in v) / len(v)
                    err[r].append(ptle if r > 1 else 1 - ptle); rho[r].append(2 * ptle * (1 - ptle)); nr += [b for _, b in v]
            print(f"{cfg:3s} {pol:10s} " + " ".join(f"{st.mean(err[r]):9.3f}" for r in RS) +
                  f" {st.mean(st.mean(err[r]) for r in RS):9.3f} {st.mean(rho[0.95]):9.3f} {st.mean(rho[1.05]):9.3f} {st.mean(nr):6.2f}")
        print()

    # PL1-aware rerun, B only, truth = PL1-free median
    print("B, correct verdict w.r.t. the PL1-free median (pairs with >= 3 PL1-free runs)")
    print(f"    {'policy':10s} " + " ".join(f"{'err@'+str(r):>9s}" for r in RS) + f" {'runs':>6s}")
    use = [p for p in pairs if sum(1 for _, f in cells[(*p, 'B')] if f < .05) >= 3]
    for pol in ("single", "median5", "pl1-rerun"):
        err = {r: [] for r in RS}; nr = []
        for p in use:
            runs = cells[(*p, "B")]; free = [x for x in runs if x[1] < .05]; m = st.median(x for x, _ in free)
            for r in RS:
                tl = r * m; e = 0
                for _ in range(SIMS // 10):
                    if pol == "pl1-rerun":
                        t, f = rng.choice(runs); used = 1
                        if t > tl and f >= .5: t = rng.choice(free)[0]; used = 2
                        tle = t > tl
                    else: tle, used = judge(pol, runs, tl, 0)
                    e += (tle if r > 1 else not tle); nr.append(used)
                err[r].append(e / (SIMS // 10))
        print(f"    {pol:10s} " + " ".join(f"{st.mean(err[r]):9.3f}" for r in RS) + f" {st.mean(nr):6.2f}")
    print(f"    ({len(use)} pairs)")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "r_pilot.jsonl")
