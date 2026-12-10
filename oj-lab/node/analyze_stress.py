"""Stress test of the one-sided rule's precondition (node-stress-1: oj-lab/sset, oj_context.md 15.14).

    python3 analyze_stress.py [node-stress-1]

Hypotheses written BEFORE node-stress-1 was run (oj_context.md 15.14). A cell is (submission, test); its E/P is
median cpu on E / median cpu on P; k = geometric mean E/P of canary_compute and canary_memory in the same run.
  HS1  at least one t1 cell of s1-s5 has (E/P)/k < 0.80 (the precondition of the one-sided rule fails).
  HS2  over the violating t1 cells: mean mis(one-sided, delta 0.20) - mis(P floor) > 0.01. Not tested if HS1 fails.
  HS3  fixed rule (final on E only if not TLE and time_E < r_min x TL_P, r_min = min E/P over canary_compute,
       canary_memory and the six xc tests): for every s cell, mis(fixed) - mis(floor) <= 0.01.
Simulation as analyze_confirm_node3.py: TL_P = r x cost_P(cell), r in {0.90, 0.95, 1.05, 1.10}, truth = r < 1,
2000 draws, one judgement on E (TL_E = k x TL_P) and one on P per draw.
Descriptive: the xc E/P curve; routed share at a realistic limit (TL_P = 2 x cost_P) under both rules; the fixed
threshold applied to node-pe-2 and node-pe-3 (r_min of this run, k of each old run; same machine).
"""
from __future__ import annotations

import math
import random
import sqlite3
import statistics as st
import sys

import analyze_node as an
from analyze_confirm_node import DRAWS, E, P, judge

DELTA = 0.20
XC_EXPECT = {"xc/t1": "16 KB, ~0.85", "xc/t2": "40 KB, very large", "xc/t3": "512 KB, ~1.6",
             "xc/t4": "1.6 MB, < 1", "xc/t5": "6 MB, > 1.4", "xc/t6": "64 MB, > 1.4"}


def open_db():
    return sqlite3.connect(an.os.path.join(an.os.path.dirname(an.os.path.abspath(an.__file__)), "../../oj/data/oj.sqlite"))


def load_run(db, eid):
    runs, bad = an.load(db, eid, P, E, 0)
    cells = {c: v for c, v in runs.items() if v[P] and v[E]}
    med = {c: (st.median(r["cpu"] for r in v[P]), st.median(r["cpu"] for r in v[E])) for c, v in cells.items()}
    can = {c: med[(c, "canary/t1")][1] / med[(c, "canary/t1")][0] for c in an.CANARIES if (c, "canary/t1") in med}
    if len(can) != 2:
        sys.exit(f"{eid}: canaries missing")
    k = math.exp(st.mean(math.log(v) for v in can.values()))
    return cells, med, can, k, bad


def simulate(cells, keys, tl_p, truth, k, thr_fixed, rnd, acc):
    """keys: the cells judged together (the tests of one submission). thr_fixed: final on E iff every ratio < it."""
    e_runs = [[r["cpu"] for r in cells[c][E]] for c in keys]
    p_runs = [[r["cpu"] for r in cells[c][P]] for c in keys]
    for _ in range(DRAWS):
        tle_e, ratios = judge(e_runs, tl_p * k, rnd)
        tle_p, _ = judge(p_runs, tl_p, rnd)
        one = tle_e or any(x >= 1 - DELTA for x in ratios)
        fix = tle_e or any(x >= thr_fixed for x in ratios)
        acc["none"] += tle_e != truth
        acc["one_sided"] += (tle_p if one else tle_e) != truth
        acc["fixed"] += (tle_p if fix else tle_e) != truth
        acc["floor"] += tle_p != truth
        acc["r_one"] += one
        acc["r_fix"] += fix
        acc["n"] += 1


def new_acc():
    return dict.fromkeys(("none", "one_sided", "fixed", "floor", "r_one", "r_fix", "n"), 0)


def rate(acc, x):
    return acc[x] / acc["n"]


def old_run(db, eid, r_min, rnd):
    """Fixed threshold on an older run: near-TL design and realistic limit (pairs A/B), per submission."""
    cells, med, _, k, _ = load_run(db, eid)
    thr = min(1.0, r_min / k)
    subs = sorted({s for s, _ in cells if an.prob_of(s) != "canary"})
    tests = {s: sorted(c for c in cells if c[0] == s) for s in subs}
    near, real = new_acc(), new_acc()
    for s in subs:
        cost = max(med[c][0] for c in tests[s])
        for r in an.RS:
            simulate(cells, tests[s], r * cost, r < 1, k, thr, rnd, near)
        a = s[:-1] + "A"
        if a in tests:
            tl = 2 * max(med[c][0] for c in tests[a])
            simulate(cells, tests[s], tl, cost > tl, k, thr, rnd, real)
    print(f"  {eid}: k {k:.3f}, threshold time_E/(k TL_P) < {thr:.3f} (one-sided: < {1 - DELTA:.2f})")
    print(f"    near-TL : mis one-sided {rate(near, 'one_sided'):.4f}  fixed {rate(near, 'fixed'):.4f}  "
          f"floor {rate(near, 'floor'):.4f}  routed one-sided {rate(near, 'r_one'):.3f}  fixed {rate(near, 'r_fix'):.3f}")
    print(f"    realistic: mis one-sided {rate(real, 'one_sided'):.4f}  fixed {rate(real, 'fixed'):.4f}  "
          f"floor {rate(real, 'floor'):.4f}  routed one-sided {rate(real, 'r_one'):.3f}  fixed {rate(real, 'r_fix'):.3f}")


def main():
    eid = sys.argv[1] if len(sys.argv) > 1 else "node-stress-1"
    db = open_db()
    cells, med, can, k, bad = load_run(db, eid)
    n_runs = sum(len(v[P]) + len(v[E]) for v in cells.values())
    print(f"{eid}: {len(cells)} cells, {n_runs} runs, {bad} bad runs excluded")
    print("canary E/P: " + ", ".join(f"{c} {v:.3f}" for c, v in can.items()) + f" -> k {k:.3f}")
    R = {c: med[c][1] / med[c][0] for c in cells}

    print("\nxc dependent-load chain (descriptive; expectation written before the run)")
    xc = sorted(c for c in cells if c[0] == "xc_cpp_A")
    for c in xc:
        print(f"  {c[1]:6s} E/P {R[c]:6.3f}  /k {R[c] / k:5.2f}   expected {XC_EXPECT.get(c[1], '?')}")
    suite = [can[c] for c in can] + [R[c] for c in xc]
    r_min = min(suite)
    thr = min(1.0, r_min / k)
    print(f"r_min over the extended canary suite: {r_min:.3f}; fixed threshold time_E/(k TL_P) < {thr:.3f}")

    rnd = random.Random(1)
    scells = sorted(c for c in cells if an.prob_of(c[0]) in ("s1", "s2", "s3", "s4", "s5"))
    rows = {}
    print(f"\n{'cell':16s} {'cost_P':>7s} {'E/P':>6s} {'/k':>5s}  {'none':>6s} {'1-side':>6s} {'fixed':>6s} "
          f"{'floor':>6s}   realistic routed: 1-side fixed")
    for c in scells:
        acc, real = new_acc(), new_acc()
        for r in an.RS:
            simulate(cells, [c], r * med[c][0], r < 1, k, thr, rnd, acc)
        simulate(cells, [c], 2 * med[c][0], False, k, thr, rnd, real)
        rows[c] = acc
        name = f"{an.prob_of(c[0])}/{c[1].split('/')[1]}"
        print(f"{name:16s} {med[c][0]:7.3f} {R[c]:6.3f} {R[c] / k:5.2f}  {rate(acc, 'none'):6.3f} "
              f"{rate(acc, 'one_sided'):6.3f} {rate(acc, 'fixed'):6.3f} {rate(acc, 'floor'):6.3f}   "
              f"{rate(real, 'r_one'):6.3f} {rate(real, 'r_fix'):6.3f}")

    print("\nHypotheses (registered before the run)")
    t1 = [c for c in scells if c[1].endswith("/t1")]
    lo = min(t1, key=lambda c: R[c])
    hs1 = R[lo] / k < 0.80
    print(f"HS1 min over t1 cells of (E/P)/k: {R[lo] / k:.3f} ({lo[0]}) < 0.80 -> {'supported' if hs1 else 'not supported'}")
    viol = [c for c in t1 if R[c] / k < 0.80]
    print("    violating t1 cells: " + (", ".join(f"{c[0]} {R[c] / k:.2f}" for c in viol) or "none"))
    t2v = [c for c in scells if c[1].endswith("/t2") and R[c] / k < 0.80]
    if t2v:
        print("    (descriptive) violating t2 cells: " + ", ".join(f"{c[0]} {R[c] / k:.2f}" for c in t2v))
    if viol:
        gap = st.mean(rate(rows[c], "one_sided") - rate(rows[c], "floor") for c in viol)
        print(f"HS2 mean mis(one-sided) - mis(floor) over violating t1 cells: {gap:+.4f} > 0.01 -> "
              f"{'supported' if gap > 0.01 else 'not supported'}")
    else:
        print("HS2 not tested (HS1 not supported)")
    worst = max(scells, key=lambda c: rate(rows[c], "fixed") - rate(rows[c], "floor"))
    g3 = rate(rows[worst], "fixed") - rate(rows[worst], "floor")
    print(f"HS3 max over s cells of mis(fixed) - mis(floor): {g3:+.4f} ({worst[0]} {worst[1]}) <= 0.01 -> "
          f"{'supported' if g3 <= 0.01 else 'not supported'}")

    print("\nFixed threshold on the earlier runs (descriptive, r_min of this run)")
    for old in ("node-pe-2", "node-pe-3"):
        old_run(db, old, r_min, rnd)


if __name__ == "__main__":
    main()
