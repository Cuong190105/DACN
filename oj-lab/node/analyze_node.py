"""Node experiment (contribution D): carry a time limit from a P-core node to an E-core node.

    python3 analyze_node.py node-pe-1 [--db ../../oj/data/oj.sqlite] [--p node_p] [--e node_e] [--min-order N]

Written and committed BEFORE the data exists (hypotheses: oj_context.md 15.10). Do not tune it on the data.

Setting. The limit of a (submission, test) cell is set on the reference node P: TL_P = r x median_P(cell),
r in {0.90, 0.95, 1.05, 1.10} (a solution r below / above the limit; r = 1 is undefined). The oracle verdict is
the one by the P median: r < 1 -> TLE, r > 1 -> AC. A run on node E is judged against TL_E = TL_P x k, where k is
the predicted E/P slowdown. Methods for k:
  M0  1 (no calibration)
  M1  canary scale, as oj.worker.health.tl_scale: geometric mean of E/P medians of the two canaries, clamped to
      [0.67, 1.5] (M1raw: not clamped)
  M2  one factor per language: geometric mean of E/P over the training cells of that language
  M3  workload model, per run: ln k = a + b*s + c*q, s = mem_stalls/cycles and q = kernel share of THAT E run
      (features the E node measures itself), least squares on the training cells (cell medians).
      isolate reports only total CPU time, so q = 1 - (ref_cycles:u / f_ref) / cpu, with f_ref of the node =
      median ref_cycles/cpu over its e1_cpp_*/t2 runs (pure compute, no syscalls), q clamped to [0, 1].
M2 and M3 are fitted leave-one-problem-out (the problem being judged is never in the training set).
Metrics: |ln(k / R)| per cell, R = median_E / median_P (the truth); mis = share of single E runs whose verdict
differs from the oracle, mean over cells and r; floor = the same for single P runs (P noise).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sqlite3
import statistics as st
from collections import defaultdict

RS = (0.90, 0.95, 1.05, 1.10)
SCALE_MIN, SCALE_MAX = 0.67, 1.5      # oj.worker.health
CANARIES = ("canary_compute", "canary_memory")


def load(db, eid, pn, en, min_order):
    runs = defaultdict(lambda: {pn: [], en: []})
    q = ("SELECT submission_id, test_id, profile, cpu_s, cycles, instructions, extra_json, sandbox_status, "
         "checker_ok FROM runs WHERE experiment_id=? AND order_idx>=? AND profile IN (?,?)")
    bad = 0
    for sid, tid, prof, cpu, cyc, ins, ex, status, ok in db.execute(q, (eid, min_order, pn, en)):
        if status or ok == 0 or not cpu:
            bad += 1
            continue
        x = json.loads(ex or "{}")
        stalls = x.get("mem_stalls")
        runs[(sid, tid)][prof].append({
            "cpu": cpu, "ref": x.get("ref_cycles"), "q": 0.0,
            "s": stalls / cyc if stalls is not None and cyc else None, "ins": ins})
    for prof in (pn, en):
        rates = [r["ref"] / r["cpu"] for (sid, tid), v in runs.items() if sid.startswith("e1_cpp_") and tid.endswith("/t2")
                 for r in v[prof] if r["ref"]]
        if not rates:
            print(f"note: no ref_cycles on {prof}: kernel share q = 0")
            continue
        f_ref = st.median(rates)
        print(f"f_ref {prof}: {f_ref / 1e9:.3f} GHz (n={len(rates)})")
        for v in runs.values():
            for r in v[prof]:
                if r["ref"]:
                    r["q"] = min(1.0, max(0.0, 1 - r["ref"] / f_ref / r["cpu"]))
    return runs, bad


def lang_of(sid):
    return sid.split("_")[1] if sid.count("_") >= 2 else "?"


def prob_of(sid):
    return sid.split("_")[0]


def fit(rows):
    """Least squares ln R = a + b s + c q on [(s, q, lnR)]; drops a feature without spread."""
    feats = [i for i in (0, 1) if len({round(r[i], 6) for r in rows}) > 1]
    X = [[1.0] + [r[i] for i in feats] for r in rows]
    y = [r[2] for r in rows]
    n = len(X[0])
    A = [[sum(X[k][i] * X[k][j] for k in range(len(X))) + (1e-9 if i == j else 0) for j in range(n)] for i in range(n)]
    bvec = [sum(X[k][i] * y[k] for k in range(len(X))) for i in range(n)]
    for i in range(n):                                   # Gauss-Jordan
        piv = A[i][i]
        for j in range(n):
            A[i][j] /= piv
        bvec[i] /= piv
        for k in range(n):
            if k != i:
                f = A[k][i]
                for j in range(n):
                    A[k][j] -= f * A[i][j]
                bvec[k] -= f * bvec[i]
    coef = {"a": bvec[0], "b": 0.0, "c": 0.0}
    for pos, i in enumerate(feats, start=1):
        coef["bc"[i]] = bvec[pos]
    return coef


def boot_ci(d, n=4000, seed=1):
    rnd = random.Random(seed)
    m = sorted(st.mean(rnd.choices(d, k=len(d))) for _ in range(n))
    return m[int(0.025 * n)], m[int(0.975 * n) - 1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment")
    ap.add_argument("--db", default=os.path.join(os.path.dirname(__file__), "../../oj/data/oj.sqlite"))
    ap.add_argument("--p", default="node_p")
    ap.add_argument("--e", default="node_e")
    ap.add_argument("--min-order", type=int, default=0, help="ignore runs before this order_idx (aborted attempt)")
    a = ap.parse_args()
    db = sqlite3.connect(a.db)
    runs, bad = load(db, a.experiment, a.p, a.e, a.min_order)
    cells = {c: v for c, v in runs.items() if v[a.p] and v[a.e]}
    med = {c: (st.median(r["cpu"] for r in v[a.p]), st.median(r["cpu"] for r in v[a.e])) for c, v in cells.items()}
    R = {c: m[1] / m[0] for c, m in med.items()}
    print(f"{a.experiment}: {len(cells)} cells, {sum(len(v[a.p]) + len(v[a.e]) for v in cells.values())} runs, "
          f"{bad} failed runs excluded")

    # M1: canaries
    can = [R[(c, "canary/t1")] for c in CANARIES if (c, "canary/t1") in R]
    if not can:
        raise SystemExit("no canary runs on both nodes: M1 cannot be computed")
    m1raw = math.exp(st.mean(math.log(x) for x in can))
    m1 = min(SCALE_MAX, max(SCALE_MIN, m1raw))
    can_txt = ", ".join(f"{c}={R[(c, 'canary/t1')]:.3f}" for c in CANARIES if (c, "canary/t1") in R)
    print(f"canary E/P: {can_txt}  -> M1 {m1:.3f} (raw {m1raw:.3f}{', CLAMPED' if m1 != m1raw else ''})")

    ev = sorted(c for c in cells if prob_of(c[0]) != "canary")
    problems = sorted({prob_of(c[0]) for c in ev})
    feat = {c: (st.median(r["s"] for r in cells[c][a.e]) if all(r["s"] is not None for r in cells[c][a.e]) else 0.0,
                st.median(r["q"] for r in cells[c][a.e])) for c in ev}

    # ---- descriptive: heterogeneity of the slowdown (HN1)
    lr = [math.log(R[c]) for c in ev]
    print(f"\nE/P slowdown over {len(ev)} cells: min {min(R[c] for c in ev):.3f}  median {st.median(R[c] for c in ev):.3f}"
          f"  max {max(R[c] for c in ev):.3f}  SD(ln R) {st.pstdev(lr):.3f}")
    for lg in sorted({lang_of(c[0]) for c in ev}):
        xs = [R[c] for c in ev if lang_of(c[0]) == lg]
        print(f"  {lg:5s} n={len(xs):2d}  min {min(xs):.3f}  median {st.median(xs):.3f}  max {max(xs):.3f}  "
              f"max/min {max(xs) / min(xs):.3f}")
    for p in problems:
        xs = [R[c] for c in ev if prob_of(c[0]) == p]
        print(f"  {p:5s} n={len(xs):2d}  median {st.median(xs):.3f}  range {min(xs):.3f}-{max(xs):.3f}")
    srt = sorted(ev, key=lambda c: (feat[c][0], feat[c][1]))
    corr_s = _corr([feat[c][0] for c in ev], lr)
    corr_q = _corr([feat[c][1] for c in ev], lr)
    print(f"  corr(ln R, s_E) = {corr_s:.2f}   corr(ln R, q_E) = {corr_q:.2f}")

    # ---- predictions per method, leave-one-problem-out for M2/M3
    def kfun(method, c, run=None):
        if method == "M0":
            return 1.0
        if method == "M1":
            return m1
        if method == "M1raw":
            return m1raw
        train = [d for d in ev if prob_of(d[0]) != prob_of(c[0])]
        if method == "M2":
            xs = [math.log(R[d]) for d in train if lang_of(d[0]) == lang_of(c[0])]
            return math.exp(st.mean(xs)) if xs else m1raw
        if method == "M3":
            key = prob_of(c[0])
            if key not in _fits:
                _fits[key] = fit([(feat[d][0], feat[d][1], math.log(R[d])) for d in train])
            f = _fits[key]
            s = run["s"] if run is not None and run["s"] is not None else feat[c][0]
            qq = run["q"] if run is not None else feat[c][1]
            return math.exp(f["a"] + f["b"] * s + f["c"] * qq)
        raise ValueError(method)

    _fits: dict = {}
    methods = ("M0", "M1", "M1raw", "M2", "M3")
    err = {m: {c: abs(math.log(kfun(m, c) / R[c])) for c in ev} for m in methods}

    def mis_cell(m, c):
        tp = med[c][0]
        wrong = 0
        n = 0
        for r in RS:
            tl = r * tp
            for run in cells[c][a.e]:
                k = kfun(m, c, run)
                tle = run["cpu"] > tl * k
                wrong += tle != (r < 1)
                n += 1
        return wrong / n

    def floor_cell(c):
        tp = med[c][0]
        w = [(run["cpu"] > r * tp) != (r < 1) for r in RS for run in cells[c][a.p]]
        return sum(w) / len(w)

    mis = {m: {c: mis_cell(m, c) for c in ev} for m in methods}
    floor = {c: floor_cell(c) for c in ev}
    print(f"\n{'method':7s} {'median |ln k/R|':>16s} {'share >5%':>10s} {'mis E':>7s}   (P floor {st.mean(floor.values()):.4f})")
    for m in methods:
        e = list(err[m].values())
        print(f"{m:7s} {st.median(e) * 100:15.1f}% {sum(x > 0.05 for x in e) / len(e):10.2f} {st.mean(mis[m].values()):7.4f}")
    by_lang = defaultdict(dict)
    for m in methods:
        for lg in sorted({lang_of(c[0]) for c in ev}):
            cs = [c for c in ev if lang_of(c[0]) == lg]
            by_lang[lg][m] = st.mean(mis[m][c] for c in cs)
    print("mis E by language: " + "  ".join(f"{lg}: " + " ".join(f"{m}={v:.3f}" for m, v in d.items())
                                            for lg, d in by_lang.items()))
    print("M3 coefficients by held-out problem: " + "; ".join(
        f"{k}: a={v['a']:.3f} b={v['b']:.3f} c={v['c']:.3f}" for k, v in sorted(_fits.items())))

    # ---- hypotheses (registered before the data, oj_context.md 15.10)
    print("\nHypotheses")
    print(f"HN1 SD(ln R) > 0.10: {st.pstdev(lr):.3f} -> {'supported' if st.pstdev(lr) > 0.10 else 'not supported'}")
    hi = [mis_r for mis_r in _mis_at(cells, med, a.e, 1.10, 1.0)]
    print(f"HN2 M0 mis at r=1.10 > 0.5: {st.mean(hi):.3f} -> {'supported' if st.mean(hi) > 0.5 else 'not supported'}")
    fl = st.mean(floor.values())
    v1 = st.mean(mis["M1"].values())
    print(f"HN3 M1 mis > 2 x P floor: {v1:.4f} vs {2 * fl:.4f} -> {'supported' if v1 > 2 * fl else 'not supported'}")
    for other in ("M1", "M2"):
        d_err = [err[other][c] - err["M3"][c] for c in ev]
        d_mis = [mis[other][c] - mis["M3"][c] for c in ev]
        lo1, hi1 = boot_ci(d_err)
        lo2, hi2 = boot_ci(d_mis)
        ok = lo1 > 0 and lo2 > 0
        print(f"HN4 M3 better than {other}: |ln k/R| diff {st.mean(d_err) * 100:+.1f} pts [{lo1 * 100:+.1f}, {hi1 * 100:+.1f}], "
              f"mis diff {st.mean(d_mis):+.4f} [{lo2:+.4f}, {hi2:+.4f}] -> {'supported' if ok else 'not supported'}")
    v3 = st.mean(mis["M3"].values())
    print(f"HN5 M3 mis <= 2 x P floor: {v3:.4f} vs {2 * fl:.4f} -> {'supported' if v3 <= 2 * fl else 'not supported'}")

    # ---- exploratory: instructions across node types (same binary, same ISA)
    ir = []
    for c in ev:
        ip = [r["ins"] for r in cells[c][a.p] if r["ins"]]
        ie = [r["ins"] for r in cells[c][a.e] if r["ins"]]
        if ip and ie:
            ir.append((lang_of(c[0]), st.median(ie) / st.median(ip)))
    if ir:
        print("\nExploratory: instructions E/P (median per cell) by language: " + "  ".join(
            f"{lg}: {st.median(x for l2, x in ir if l2 == lg):.4f} "
            f"[{min(x for l2, x in ir if l2 == lg):.4f}, {max(x for l2, x in ir if l2 == lg):.4f}]"
            for lg in sorted({l for l, _ in ir})))
    print("\nPer cell (sorted by s_E): cell, R, s_E, q_E, k M1/M2/M3")
    for c in srt:
        print(f"  {c[0]:15s} {c[1]:9s} R={R[c]:.3f} s={feat[c][0]:.3f} q={feat[c][1]:.3f}  "
              f"k={kfun('M1', c):.3f}/{kfun('M2', c):.3f}/{kfun('M3', c):.3f}")


def _mis_at(cells, med, en, r, k):
    for c, v in cells.items():
        if prob_of(c[0]) == "canary":
            continue
        tl = r * med[c][0] * k
        yield sum((run["cpu"] > tl) != (r < 1) for run in v[en]) / len(v[en])


def _corr(x, y):
    mx, my = st.mean(x), st.mean(y)
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy) if sx and sy else float("nan")


if __name__ == "__main__":
    main()
