"""Second confirmation: one-sided routing on the slower node (node-pe-3: oj-lab/dset, programs that chose nothing).

    python3 analyze_confirm_node3.py [node-pe-3]

Hypotheses written BEFORE node-pe-3 was run (oj_context.md 15.12). Fixed after node-pe-2 (where the rule was found,
exploratory): the rule of oj.worker.worker.borderline_tests(direction='slower'): on E (slower than P by its TL
scale) every TLE, and every AC with a judged test at >= (1 - DELTA) x the limit, is re-decided by one judgement
on P; DELTA = 0.20 (ROUTE_MARGIN_ONE_SIDED); k = the canaries' geometric mean E/P, in [0.4, 2.5].
  HA1  with one-sided routing E is as good as P's own noise: mean mis(one-sided) - mean mis(P floor) <= 0.01
       (node-pe-1: -0.001, node-pe-2: 0.000, exploratory).
  HA2  the rule's precondition holds: no program is relatively faster on E than the factor says by more than
       1 - DELTA, i.e. min over submissions of (cost_E / cost_P) / k >= 0.80 (node-pe-1/2: 1.34 / 1.64 = 0.81).
  HA3  one-sided routing gives fewer wrong verdicts than the symmetric +-0.30 band tested in node-pe-2: paired
       bootstrap over the 18 submissions, 95% CI of mis(band) - mis(one-sided) above 0.
Same simulation as analyze_confirm_node.py (near-TL design: TL_P = r x cost_P(s), r in {0.90, 0.95, 1.05, 1.10}).
Descriptive (no hypothesis): share routed; the same at a realistic limit, TL_P = 2 x cost_P(A) of the pair (A and B
judged; truth = cost_P(s) > TL_P), where most programs are far from the limit.
"""
from __future__ import annotations

import math
import random
import sqlite3
import statistics as st
import sys

import analyze_node as an
from analyze_confirm_node import DRAWS, E, P, SCALE_MAX, SCALE_MIN, judge

DELTA = 0.20
BAND = 0.30


def one_sided(tle, ratios, d=DELTA):
    return tle or any(x >= 1 - d for x in ratios)


def main():
    eid = sys.argv[1] if len(sys.argv) > 1 else "node-pe-3"
    db = sqlite3.connect(an.os.path.join(an.os.path.dirname(an.os.path.abspath(an.__file__)), "../../oj/data/oj.sqlite"))
    runs, bad = an.load(db, eid, P, E, 0)
    cells = {c: v for c, v in runs.items() if v[P] and v[E]}
    if not cells:
        sys.exit(f"no runs for {eid}")
    med = {c: (st.median(r["cpu"] for r in v[P]), st.median(r["cpu"] for r in v[E])) for c, v in cells.items()}
    can = {c: med[(c, "canary/t1")][1] / med[(c, "canary/t1")][0] for c in an.CANARIES if (c, "canary/t1") in med}
    if len(can) != 2:
        sys.exit("canaries missing")
    k_raw = math.exp(st.mean(math.log(v) for v in can.values()))
    k = min(SCALE_MAX, max(SCALE_MIN, k_raw))
    subs = sorted({s for s, _ in cells if an.prob_of(s) != "canary"})
    tests = {s: sorted(t for (x, t) in cells if x == s) for s in subs}
    n_runs = sum(len(v[P]) + len(v[E]) for v in cells.values())
    print(f"{eid}: {len(subs)} submissions, {len(cells)} cells, {n_runs} runs, {bad} bad runs excluded")
    print("canary E/P: " + ", ".join(f"{c} {v:.3f}" for c, v in can.items()) + f" -> k {k_raw:.3f} (used {k:.3f})")

    def cost(s, i):
        return max(med[(s, t)][i] for t in tests[s])

    def simulate(s, tl_p, truth, rnd, acc):
        e_runs = [[r["cpu"] for r in cells[(s, t)][E]] for t in tests[s]]
        p_runs = [[r["cpu"] for r in cells[(s, t)][P]] for t in tests[s]]
        for _ in range(DRAWS):
            tle_e, ratios = judge(e_runs, tl_p * k, rnd)
            tle_p, _ = judge(p_runs, tl_p, rnd)
            one = one_sided(tle_e, ratios)
            band = any(abs(x - 1) <= BAND for x in ratios)
            acc["none"] += tle_e != truth
            acc["one_sided"] += (tle_p if one else tle_e) != truth
            acc["band"] += (tle_p if band else tle_e) != truth
            acc["floor"] += tle_p != truth
            acc["routed"] += one
            acc["n"] += 1

    rnd = random.Random(1)
    rows = []
    for s in subs:
        acc = dict.fromkeys(("none", "one_sided", "band", "floor", "routed", "n"), 0)
        for r in an.RS:
            simulate(s, r * cost(s, 0), r < 1, rnd, acc)
        rows.append({"sub": s, "R": cost(s, 1) / cost(s, 0), "cost_p": cost(s, 0),
                     **{x: acc[x] / acc["n"] for x in acc if x != "n"}})
    print(f"\n{'submission':12s} {'cost_P':>7s} {'E/P':>6s} {'/k':>5s}  {'none':>6s} {'band':>6s} {'1-side':>6s} "
          f"{'floor':>6s} {'routed':>6s}")
    for x in rows:
        print(f"{x['sub']:12s} {x['cost_p']:7.3f} {x['R']:6.3f} {x['R'] / k_raw:5.2f}  {x['none']:6.3f} {x['band']:6.3f} "
              f"{x['one_sided']:6.3f} {x['floor']:6.3f} {x['routed']:6.2f}")
    mean = {x: st.mean(r[x] for r in rows) for x in ("none", "band", "one_sided", "floor", "routed")}
    print("mean: " + "  ".join(f"{x} {v:.4f}" for x, v in mean.items()))

    print("\nRealistic limit (descriptive): TL_P = 2 x cost_P(A) of the pair, one judgement on E")
    real = dict.fromkeys(("none", "one_sided", "band", "floor", "routed", "n"), 0)
    for s in subs:
        a = s[:-1] + "A"
        if a in tests:
            tl = 2 * cost(a, 0)
            simulate(s, tl, cost(s, 0) > tl, rnd, real)
    print("  " + "  ".join(f"{x} {real[x] / real['n']:.4f}" for x in ("none", "band", "one_sided", "floor", "routed")))

    print("\nHypotheses (registered before the run)")
    gap = mean["one_sided"] - mean["floor"]
    print(f"HA1 mis(one-sided) - mis(floor): {gap:+.4f} <= 0.01 -> {'supported' if gap <= 0.01 else 'not supported'}")
    lo_s = min(rows, key=lambda x: x["R"])
    m = lo_s["R"] / k_raw
    print(f"HA2 min (E/P) / k: {m:.3f} ({lo_s['sub']}) >= 0.80 -> {'supported' if m >= 0.80 else 'not supported'}")
    d = [x["band"] - x["one_sided"] for x in rows]
    lo, hi = an.boot_ci(d)
    print(f"HA3 mis(band) - mis(one-sided): {st.mean(d):+.4f} [{lo:+.4f}, {hi:+.4f}] -> "
          f"{'supported' if lo > 0 else 'not supported'}")


if __name__ == "__main__":
    main()
