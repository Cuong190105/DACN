"""Confirmation of reference-node routing (node-pe-2: oj-lab/cset, programs that chose nothing).

    python3 analyze_confirm_node.py [node-pe-2]

Hypotheses written BEFORE node-pe-2 was run (oj_context.md 15.11). Everything below is fixed from node-pe-1:
the band DELTA = 0.30 (oj.worker.worker.ROUTE_MARGIN), the TL factor = the canaries' geometric mean E/P, clamped
to the system's sanity range [0.4, 2.5] (oj.worker.health), and the thresholds.
  HC1  routing gives fewer wrong verdicts on E than the canary factor alone: paired bootstrap over the 18
       submissions, 95% CI of mis(no route) - mis(route) above 0.
  HC2  with routing, E is close to P's own noise: mean mis(route) - mean mis(P floor) <= 0.05
       (node-pe-1, cell level, exploratory: 0.050 - 0.014 = 0.036).
  HC3  (replicates the node-pe-1 exploratory finding, 18/18) within each (problem, language) pair, variant B
       (by design the less efficient use of memory: more traffic, hashing, worse access order) slows down more
       on E than variant A: rho_E > rho_P, rho = cost(B)/cost(A); one-sided sign test over the 9 pairs,
       p < 0.05 (at least 8 of 9).

Verdict of one judgement, as the worker makes it (oj.worker.worker.work, contest profile with stop_on_fail):
  every submission is judged (A and B). cost_X(s) = max over its tests of the median CPU time on node X.
  For r in {0.90, 0.95, 1.05, 1.10}: TL_P = r * cost_P(s) (oracle: r < 1 -> TLE), limit on E = TL_P * k.
  One run per test drawn at random (2000 draws), tests in order, stop at the first TLE.
  no route: that E verdict. route: if a judged test is within +-DELTA of the E limit, the verdict of one P judgement
  with TL_P instead. floor: one P judgement with TL_P.
Descriptive (no hypothesis): share routed, mis for DELTA in {0, 0.1, 0.2, 0.3, 0.4}, the old clamp (1.5).
"""
from __future__ import annotations

import math
import random
import sqlite3
import statistics as st
import sys

import analyze_node as an

DRAWS = 2000
DELTA = 0.30
SCALE_MIN, SCALE_MAX = 0.4, 2.5
P, E = "node_p", "node_e"


def judge(runs_by_test, limit, rnd):
    """(tle, ratios of the judged tests) for one judgement: one random run per test, stop at the first TLE."""
    ratios = []
    for t in runs_by_test:
        x = rnd.choice(t) / limit
        ratios.append(x)
        if x > 1:
            return True, ratios
    return False, ratios


def main():
    eid = sys.argv[1] if len(sys.argv) > 1 else "node-pe-2"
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

    rnd = random.Random(1)
    deltas = (0.0, 0.10, 0.20, DELTA, 0.40)
    rows = []
    for s in subs:
        e_runs = [[r["cpu"] for r in cells[(s, t)][E]] for t in tests[s]]
        p_runs = [[r["cpu"] for r in cells[(s, t)][P]] for t in tests[s]]
        acc = {"none": 0, "route": 0, "floor": 0, "routed": 0, "old_clamp": 0, **{f"d{d}": 0 for d in deltas}}
        n = 0
        for r in an.RS:
            tl_p = r * cost(s, 0)
            truth = r < 1
            for _ in range(DRAWS):
                tle_e, ratios = judge(e_runs, tl_p * k, rnd)
                tle_p, _ = judge(p_runs, tl_p, rnd)
                tle_old, _ = judge(e_runs, tl_p * min(1.5, max(0.67, k_raw)), rnd)
                acc["none"] += tle_e != truth
                acc["floor"] += tle_p != truth
                acc["old_clamp"] += tle_old != truth
                for d in deltas:
                    near = any(abs(x - 1) <= d for x in ratios)
                    acc[f"d{d}"] += (tle_p if near else tle_e) != truth
                    if d == DELTA:
                        acc["route"] += (tle_p if near else tle_e) != truth
                        acc["routed"] += near
                n += 1
        rows.append({"sub": s, "R": cost(s, 1) / cost(s, 0), "cost_p": cost(s, 0), **{x: v / n for x, v in acc.items()}})

    print(f"\n{'submission':12s} {'cost_P':>7s} {'E/P':>6s}  {'none':>6s} {'route':>6s} {'floor':>6s} {'routed':>6s}")
    for x in rows:
        print(f"{x['sub']:12s} {x['cost_p']:7.3f} {x['R']:6.3f}  {x['none']:6.3f} {x['route']:6.3f} {x['floor']:6.3f} "
              f"{x['routed']:6.2f}")
    mean = {x: st.mean(r[x] for r in rows) for x in rows[0] if x not in ("sub",)}
    print(f"mean: none {mean['none']:.4f}  route {mean['route']:.4f}  floor {mean['floor']:.4f}  "
          f"routed {mean['routed']:.2f}  old clamp {mean['old_clamp']:.4f}")
    print("mis by band: " + "  ".join(f"{d:.2f} {mean[f'd{d}']:.4f}" for d in deltas))
    e = sorted(abs(math.log(x["R"] / k_raw)) for x in rows)
    print(f"|ln(E/P / k)| median {st.median(e) * 100:.1f}%, max {e[-1] * 100:.1f}%, "
          f"share within ln(1.3) {sum(v <= math.log(1 + DELTA) for v in e) / len(e):.2f}")

    print("\nPairs (problem, language): rho = cost(B) / cost(A)")
    match = 0
    pairs = sorted({(an.prob_of(s), an.lang_of(s)) for s in subs})
    for prob, lang in pairs:
        a, b = f"{prob}_{lang}_A", f"{prob}_{lang}_B"
        if a not in tests or b not in tests:
            continue
        rp, re_ = cost(b, 0) / cost(a, 0), cost(b, 1) / cost(a, 1)
        ok = re_ > rp
        match += ok
        print(f"  {prob}_{lang:5s} rho_P {rp:6.3f} rho_E {re_:6.3f} ln(rho_E/rho_P) {math.log(re_ / rp):+.3f} "
              f"{'B slows more' if ok else 'no'}")
    npairs = len(pairs)
    p_sign = sum(math.comb(npairs, i) for i in range(match, npairs + 1)) / 2 ** npairs

    print("\nHypotheses (registered before the run)")
    d = [x["none"] - x["route"] for x in rows]
    lo, hi = an.boot_ci(d)
    print(f"HC1 mis(none) - mis(route): {st.mean(d):+.4f} [{lo:+.4f}, {hi:+.4f}] -> "
          f"{'supported' if lo > 0 else 'not supported'}")
    gap = mean["route"] - mean["floor"]
    print(f"HC2 mis(route) - mis(floor): {gap:.4f} <= 0.05 -> {'supported' if gap <= 0.05 else 'not supported'}")
    print(f"HC3 B slows more on E than A: {match}/{npairs}, one-sided sign test p = {p_sign:.4f} -> "
          f"{'supported' if p_sign < 0.05 else 'not supported'}")


if __name__ == "__main__":
    main()
