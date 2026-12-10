"""Stress test of the one-sided rule's precondition (node-stress-1: oj-lab/sset, oj_context.md 15.14 + amendment).

    python3 analyze_stress.py [node-stress-1]          (OJ_DB=path overrides the database, for dry runs)

Hypotheses written BEFORE node-stress-1 was run (oj_context.md 15.14; HS4 added by the amendment, still before data).
A cell is (submission, test); its E/P is median cpu on E / median cpu on P; k = geometric mean E/P of canary_compute
and canary_memory in the same run. r_min = min E/P over the registered suite {canary_compute, canary_memory, xc t1-t6}.
  HS1  at least one t1 cell of s1-s5 has (E/P)/k < 0.80 (the precondition of the one-sided rule fails).
  HS2  over the violating t1 cells: mean mis(one-sided, delta 0.20) - mis(P floor) > 0.01. Not tested if HS1 fails.
  HS3  fixed rule (final on E only if not TLE and time_E < r_min x TL_P): every s cell has mis(fixed) - mis(floor) <= 0.01.
  HS4  the same for every held-out cell (xh t1-t3: chain at 24 KB, 1.0 MB, 1.9 MB; xb t1-t2: unpredictable branches),
       which are NOT used for r_min.
Simulation as analyze_confirm_node3.py: TL_P = r x cost_P(cell), r in {0.90, 0.95, 1.05, 1.10}, truth = r < 1,
2000 draws, one judgement on E (TL_E = k x TL_P) and one on P per draw. Per cell, i.e. each test judged alone: the worst
case compared with judging a submission whose TL comes from its slowest test.
Descriptive: xc curve; r_min three ways (registered; + xb; + xh + xb); noise margin eps = 3 x median robust CV on E of the
registered suite, threshold r_min x (1 - eps); lenient (TLE judged AC) vs harsh (AC judged TLE) errors; routed share at a
realistic limit; G = 1 + (1 - f) n_E / (k_eff n_P), k_eff = 2.0, with f from node-pe-2 + node-pe-3 at the realistic limit
under each rule (registered reading: G_fixed < 1.1 on the i5-1240P -> recommend homogeneous pools or the screening rule);
anchors: share of node-pe-1/2/3 cells with E/P < 2 r_min; screening baseline (E finalises only non-timing rejections,
WA/RE/MLE/OLE/CE) as a function of f = share AC + TLE (CodeNet ~0.59); sensitivity excluding runs whose L2 peers
(CPU 3 / CPU 13-15) were busy > 10%.
"""
from __future__ import annotations

import json
import math
import os
import random
import sqlite3
import statistics as st
import sys

import analyze_node as an
from analyze_confirm_node import DRAWS, E, P, judge

DELTA = 0.20
PEER_BUSY_MAX = 0.10
K_EFF = 2.0
MACHINES = (("i5-1240P", 4, 8), ("i9-13900H", 6, 8), ("i7-12700", 8, 4))
XC_EXPECT = {"xc/t1": "16 KB, ~0.85", "xc/t2": "40 KB, very large", "xc/t3": "512 KB, ~1.6",
             "xc/t4": "1.6 MB, < 1", "xc/t5": "6 MB, > 1.4", "xc/t6": "64 MB, > 1.4"}
HOLDOUT = ("xh_cpp_A", "xb_cpp_A")


def open_db():
    path = os.environ.get("OJ_DB") or os.path.join(os.path.dirname(os.path.abspath(an.__file__)), "../../oj/data/oj.sqlite")
    return sqlite3.connect(path)


def load_new(db, eid):
    """Runs of this experiment with the L2-peer busy share and the power state of each run."""
    q = ("SELECT submission_id, test_id, profile, cpu_s, extra_json, hw_before_json, sandbox_status, checker_ok "
         "FROM runs WHERE experiment_id=? AND profile IN (?,?)")
    cells, bad, power_bad, turbo_flag = {}, 0, 0, 0
    for sid, tid, prof, cpu, ex, hb, status, ok in db.execute(q, (eid, P, E)):
        if status or ok == 0 or not cpu:
            bad += 1
            continue
        x, h = json.loads(ex or "{}"), json.loads(hb or "{}")
        turbo_flag += "turbo_mismatch" in (x.get("flags") or [])     # reported, not excluded (as earlier runs)
        if h.get("platform_profile") not in (None, "performance") or h.get("ac_online") == 0:
            power_bad += 1
            continue
        busy = [v for v in (x.get("l2_peers_busy") or {}).values() if v is not None]
        cells.setdefault((sid, tid), {P: [], E: []})[prof].append({"cpu": cpu, "peer": max(busy) if busy else None})
    return {c: v for c, v in cells.items() if v[P] and v[E]}, bad, power_bad, turbo_flag


def medians(cells):
    return {c: (st.median(r["cpu"] for r in v[P]), st.median(r["cpu"] for r in v[E])) for c, v in cells.items()}


def kfactor(med):
    can = {c: med[(c, "canary/t1")][1] / med[(c, "canary/t1")][0] for c in an.CANARIES if (c, "canary/t1") in med}
    if len(can) != 2:
        sys.exit("canaries missing")
    return can, math.exp(st.mean(math.log(v) for v in can.values()))


def rcv(xs):
    m = st.median(xs)
    return 1.4826 * st.median(abs(x - m) for x in xs) / m


def new_acc():
    return dict.fromkeys(("none", "one_sided", "fixed", "fixed_eps", "floor", "r_one", "r_fix", "r_eps",
                          "len_one", "harsh_one", "len_fix", "harsh_fix", "n"), 0)


def rate(acc, x):
    return acc[x] / acc["n"]


def simulate(cells, keys, tl_p, truth, k, thr, thr_eps, rnd, acc):
    """keys: cells judged together (tests of one submission). thr/thr_eps: final on E iff every ratio below it."""
    e_runs = [[r["cpu"] for r in cells[c][E]] for c in keys]
    p_runs = [[r["cpu"] for r in cells[c][P]] for c in keys]
    for _ in range(DRAWS):
        tle_e, ratios = judge(e_runs, tl_p * k, rnd)
        tle_p, _ = judge(p_runs, tl_p, rnd)
        one = tle_e or any(x >= 1 - DELTA for x in ratios)
        fix = tle_e or any(x >= thr for x in ratios)
        eps = tle_e or any(x >= thr_eps for x in ratios)
        v_one, v_fix = (tle_p if one else tle_e), (tle_p if fix else tle_e)
        acc["none"] += tle_e != truth
        acc["one_sided"] += v_one != truth
        acc["fixed"] += v_fix != truth
        acc["fixed_eps"] += (tle_p if eps else tle_e) != truth
        acc["floor"] += tle_p != truth
        acc["len_one"] += truth and not v_one          # should be TLE, judged AC
        acc["harsh_one"] += (not truth) and v_one      # should be AC, judged TLE
        acc["len_fix"] += truth and not v_fix
        acc["harsh_fix"] += (not truth) and v_fix
        acc["r_one"] += one
        acc["r_fix"] += fix
        acc["r_eps"] += eps
        acc["n"] += 1


def cell_rows(cells, med, keys, k, thr, thr_eps, rnd):
    rows = {}
    for c in keys:
        acc, real = new_acc(), new_acc()
        for r in an.RS:
            simulate(cells, [c], r * med[c][0], r < 1, k, thr, thr_eps, rnd, acc)
        simulate(cells, [c], 2 * med[c][0], False, k, thr, thr_eps, rnd, real)
        rows[c] = (acc, real)
    return rows


def name(c):
    return f"{an.prob_of(c[0])}/{c[1].split('/')[1]}"


def print_rows(rows, med, k, r_min):
    print(f"{'cell':9s} {'cost_P':>7s} {'E/P':>6s} {'/k':>5s} {'/rmin':>6s}  {'1-side':>6s} {'fixed':>6s} {'fix+e':>6s} "
          f"{'floor':>6s} {'len1':>5s} {'lenF':>5s}  realistic routed: 1-side fixed fix+e")
    for c, (acc, real) in rows.items():
        R = med[c][1] / med[c][0]
        print(f"{name(c):9s} {med[c][0]:7.3f} {R:6.3f} {R / k:5.2f} {R / r_min:6.2f}  {rate(acc, 'one_sided'):6.3f} "
              f"{rate(acc, 'fixed'):6.3f} {rate(acc, 'fixed_eps'):6.3f} {rate(acc, 'floor'):6.3f} "
              f"{rate(acc, 'len_one'):5.3f} {rate(acc, 'len_fix'):5.3f}  "
              f"{rate(real, 'r_one'):6.3f} {rate(real, 'r_fix'):6.3f} {rate(real, 'r_eps'):6.3f}")


def gap(acc, x):
    return rate(acc, x) - rate(acc, "floor")


def g_cap(f, n_p, n_e):
    return 1 + (1 - f) * n_e / (K_EFF * n_p)


def hypotheses(rows, med, k, label=""):
    R = {c: med[c][1] / med[c][0] for c in med}
    s = [c for c in rows if an.prob_of(c[0]) in ("s1", "s2", "s3", "s4", "s5")]
    t1 = [c for c in s if c[1].endswith("/t1")]
    hold = [c for c in rows if c[0] in HOLDOUT]
    lo = min(t1, key=lambda c: R[c])
    print(f"HS1{label} min over t1 cells of (E/P)/k: {R[lo] / k:.3f} ({name(lo)}) < 0.80 -> "
          f"{'supported' if R[lo] / k < 0.80 else 'not supported'}")
    viol = [c for c in t1 if R[c] / k < 0.80]
    print("    violating t1 cells: " + (", ".join(f"{name(c)} {R[c] / k:.2f}" for c in viol) or "none"))
    t2v = [c for c in s if c[1].endswith("/t2") and R[c] / k < 0.80]
    if t2v:
        print("    (descriptive) violating t2 cells: " + ", ".join(f"{name(c)} {R[c] / k:.2f}" for c in t2v))
    if viol:
        g2 = st.mean(gap(rows[c][0], "one_sided") for c in viol)
        print(f"HS2{label} mean mis(one-sided) - mis(floor) over violating t1 cells: {g2:+.4f} > 0.01 -> "
              f"{'supported' if g2 > 0.01 else 'not supported'}")
    else:
        print(f"HS2{label} not tested (HS1 not supported)")
    for hs, group in (("HS3", s), ("HS4", hold)):
        w = max(group, key=lambda c: gap(rows[c][0], "fixed"))
        g = gap(rows[w][0], "fixed")
        print(f"{hs}{label} max mis(fixed) - mis(floor) over {'s' if hs == 'HS3' else 'held-out'} cells: {g:+.4f} "
              f"({name(w)}) <= 0.01 -> {'supported' if g <= 0.01 else 'not supported'}")


def old_runs(db, r_min, eps, rnd):
    """Rules on node-pe-2 and node-pe-3 (r_min of this run, k of each old run; same machine): realistic limit, pairs."""
    pooled = new_acc()
    for eid in ("node-pe-2", "node-pe-3"):
        runs, _ = an.load(db, eid, P, E, 0)
        cells = {c: v for c, v in runs.items() if v[P] and v[E]}
        med = medians(cells)
        _, k = kfactor(med)
        thr, thr_eps = min(1.0, r_min / k), min(1.0, r_min * (1 - eps) / k)
        subs = sorted({s for s, _ in cells if an.prob_of(s) != "canary"})
        tests = {s: sorted(c for c in cells if c[0] == s) for s in subs}
        real = new_acc()
        for s in subs:
            a = s[:-1] + "A"
            if a in tests:
                tl = 2 * max(med[c][0] for c in tests[a])
                cost = max(med[c][0] for c in tests[s])
                simulate(cells, tests[s], tl, cost > tl, k, thr, thr_eps, rnd, real)
        for x in real:
            pooled[x] += real[x]
        print(f"  {eid}: k {k:.3f}; routed one-sided {rate(real, 'r_one'):.3f}, fixed {rate(real, 'r_fix'):.3f}, "
              f"fixed+eps {rate(real, 'r_eps'):.3f}; mis one-sided {rate(real, 'one_sided'):.4f}, "
              f"fixed {rate(real, 'fixed'):.4f}, floor {rate(real, 'floor'):.4f}")
    return {x: rate(pooled, y) for x, y in (("one-sided", "r_one"), ("fixed", "r_fix"), ("fixed+eps", "r_eps"))}


def main():
    eid = sys.argv[1] if len(sys.argv) > 1 else "node-stress-1"
    db = open_db()
    cells, bad, power_bad, turbo_flag = load_new(db, eid)
    if not cells:
        sys.exit(f"no runs for {eid}")
    med = medians(cells)
    can, k = kfactor(med)
    n_runs = sum(len(v[P]) + len(v[E]) for v in cells.values())
    print(f"{eid}: {len(cells)} cells, {n_runs} runs; excluded {bad} failed, {power_bad} not on performance/AC; "
          f"{turbo_flag} kept runs flagged turbo_mismatch" + ("  <-- check no_turbo" if turbo_flag else ""))
    print("canary E/P: " + ", ".join(f"{c} {v:.3f}" for c, v in can.items()) + f" -> k {k:.3f}")
    R = {c: med[c][1] / med[c][0] for c in cells}
    peer = [r["peer"] for v in cells.values() for side in (P, E) for r in v[side] if r["peer"] is not None]
    if peer:
        print(f"L2 peers busy (max over peers, per run): median {st.median(peer):.3f}, max {max(peer):.3f}, "
              f"runs > {PEER_BUSY_MAX:.2f}: {sum(p > PEER_BUSY_MAX for p in peer)}/{len(peer)}")

    print("\nxc dependent-load chain (descriptive; expectation written before the run)")
    xc = sorted(c for c in cells if c[0] == "xc_cpp_A")
    for c in xc:
        print(f"  {c[1]:6s} E/P {R[c]:6.3f}  /k {R[c] / k:5.2f}   expected {XC_EXPECT.get(c[1], '?')}")
    hold = sorted(c for c in cells if c[0] in HOLDOUT)
    for c in hold:
        print(f"  {name(c):6s} E/P {R[c]:6.3f}  /k {R[c] / k:5.2f}   (held out)")
    reg = [can[c] for c in can] + [R[c] for c in xc]
    r_min = min(reg)
    xb = [R[c] for c in hold if c[0] == "xb_cpp_A"]
    print(f"r_min registered {r_min:.3f}; + xb {min(reg + xb):.3f}; + xh + xb {min(reg + [R[c] for c in hold]):.3f}")
    suite = [("canary_compute", "canary/t1"), ("canary_memory", "canary/t1")] + xc
    eps = 3 * st.median(rcv([r["cpu"] for r in cells[c][E]]) for c in suite)
    thr, thr_eps = min(1.0, r_min / k), min(1.0, r_min * (1 - eps) / k)
    print(f"eps = 3 x median robust CV on E = {eps:.3f}; thresholds time_E/(k TL_P) < {thr:.3f} (fixed), "
          f"< {thr_eps:.3f} (fixed + eps)")

    rnd = random.Random(1)
    keys = sorted(c for c in cells if an.prob_of(c[0]) in ("s1", "s2", "s3", "s4", "s5")) + hold
    rows = cell_rows(cells, med, keys, k, thr, thr_eps, rnd)
    print()
    print_rows(rows, med, k, r_min)
    print("(len1/lenF: share of draws where a should-be-TLE was judged AC, one-sided / fixed)")

    print("\nHypotheses (registered before the run)")
    hypotheses(rows, med, k)

    print(f"\nSensitivity (descriptive): runs with L2 peers busy > {PEER_BUSY_MAX:.2f} excluded")
    quiet = {c: {s: [r for r in v[s] if r["peer"] is None or r["peer"] <= PEER_BUSY_MAX] for s in (P, E)}
             for c, v in cells.items()}
    quiet = {c: v for c, v in quiet.items() if v[P] and v[E]}
    if len(quiet) == len(cells):
        med_q = medians(quiet)
        _, k_q = kfactor(med_q)
        r_min_q = min([med_q[c][1] / med_q[c][0] for c in suite])
        rows_q = cell_rows(quiet, med_q, keys, k_q, min(1.0, r_min_q / k_q), min(1.0, r_min_q * (1 - eps) / k_q), rnd)
        print(f"  k {k_q:.3f}, r_min {r_min_q:.3f}")
        hypotheses(rows_q, med_q, k_q, label=" (quiet)")
    else:
        print(f"  {len(cells) - len(quiet)} cells lose all runs on one node; not computed")

    print("\nCost (descriptive): rules applied to node-pe-2 + node-pe-3 at the realistic limit (TL_P = 2 x cost_P(A))")
    f = old_runs(db, r_min, eps, rnd)
    print(f"  G = 1 + (1 - f) n_E / ({K_EFF} n_P):")
    for m, n_p, n_e in MACHINES:
        print(f"    {m:10s} " + "  ".join(f"{rule} f={v:.3f} G={g_cap(v, n_p, n_e):.2f}" for rule, v in f.items()))
    g_fix = g_cap(f["fixed"], 4, 8)
    print(f"  registered reading: G_fixed on i5-1240P = {g_fix:.2f} "
          + ("< 1.1 -> recommend homogeneous pools or the screening rule" if g_fix < 1.1 else ">= 1.1 -> fixed rule worth keeping"))
    print("  anchors (descriptive): share of earlier cells with E/P < 2 x r_min, i.e. finalisable on E at u = 0.5")
    for old_eid in ("node-pe-1", "node-pe-2", "node-pe-3"):
        runs, _ = an.load(db, old_eid, P, E, 0)
        r_old = [st.median(r["cpu"] for r in v[E]) / st.median(r["cpu"] for r in v[P])
                 for c, v in runs.items() if v[P] and v[E] and an.prob_of(c[0]) != "canary"]
        print(f"    {old_eid}: {sum(x < 2 * r_min for x in r_old) / len(r_old):.2f} of {len(r_old)} cells")
    print("  screening baseline (E finalises only WA/RE/MLE/OLE/CE, every AC and TLE decided on P), f = share AC + TLE;")
    print("  CodeNet: AC 53.6%, TLE ~5% (status chart) -> f ~ 0.59; 0.55-0.65 for sensitivity:")
    for m, n_p, n_e in MACHINES:
        print(f"    {m:10s} " + "  ".join(f"f={x:.2f} G={g_cap(x, n_p, n_e):.2f}" for x in (0.55, 0.59, 0.65)))


if __name__ == "__main__":
    main()
