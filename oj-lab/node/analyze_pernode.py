"""TL per node type, from reference solutions measured on that node type (node-pe-1 data, no new runs).

    python3 analyze_pernode.py [node-pe-1]

Hypotheses written BEFORE this script was first run (oj_context.md 15.10, "TL theo loại node"):
  HT1  per-node TL (T1) gives fewer wrong verdicts on E than the best single-factor transfer of the node
       experiment (M2, factor per language): paired bootstrap over (problem, language) pairs, 95% CI of
       mis(M2) - mis(T1) above 0.
  HT2  T1 is consistent across node types within noise: mis_E(T1) <= 2 x the P floor.

Setting, per (problem, language) pair (18 pairs: 6 problems x 3 languages):
  reference = variant A, judged = variant B. cost_X(sub) = max over tests of the median CPU time on node X
  (as oj limits compute: median on the slowest test, all 16 runs). rho_P = cost_P(B) / cost_P(A).
  For r in {0.90, 0.95, 1.05, 1.10}: mult m = r * rho_P, TL_P = m * cost_P(A), so B sits r away from the limit
  on P; oracle: r < 1 -> TLE (B too slow), r > 1 -> AC.
  A verdict = one run per test of B (single runs drawn at random, 2000 draws), TLE if any test exceeds the limit.
  Limits on E:
    T1     m * cost_E(A)                      (TL recomputed from the reference on the E node)
    M1raw  TL_P * canary factor               (not clamped)
    M2     TL_P * language factor             (leave-one-problem-out, as in analyze_node)
  floor: the same verdict on P with TL_P (P noise).
"""
from __future__ import annotations

import math
import random
import sqlite3
import statistics as st
import sys

import analyze_node as an

DRAWS = 2000


def main():
    eid = sys.argv[1] if len(sys.argv) > 1 else "node-pe-1"
    db = sqlite3.connect(an.os.path.join(an.os.path.dirname(an.os.path.abspath(an.__file__)), "../../oj/data/oj.sqlite"))
    runs, _ = an.load(db, eid, "node_p", "node_e", 0)
    P, E = "node_p", "node_e"
    cells = {c: v for c, v in runs.items() if v[P] and v[E]}
    med = {c: (st.median(r["cpu"] for r in v[P]), st.median(r["cpu"] for r in v[E])) for c, v in cells.items()}
    R = {c: m[1] / m[0] for c, m in med.items()}
    ev = [c for c in cells if an.prob_of(c[0]) != "canary"]
    m1raw = math.exp(st.mean(math.log(R[(c, "canary/t1")]) for c in an.CANARIES))

    def m2(prob, lang):
        xs = [math.log(R[d]) for d in ev if an.prob_of(d[0]) != prob and an.lang_of(d[0]) == lang]
        return math.exp(st.mean(xs))

    def tests_of(sid):
        return sorted(t for (s, t) in cells if s == sid)

    def cost(sid, node):
        return max(med[(sid, t)][0 if node == P else 1] for t in tests_of(sid))

    rnd = random.Random(1)
    pairs = sorted({(an.prob_of(s), an.lang_of(s)) for s, _ in ev})
    rows = []
    for prob, lang in pairs:
        a, b = f"{prob}_{lang}_A", f"{prob}_{lang}_B"
        if not tests_of(a) or not tests_of(b):
            continue
        rho_p = cost(b, P) / cost(a, P)
        rho_e = cost(b, E) / cost(a, E)
        k2 = m2(prob, lang)
        res = {"T1": 0, "M1raw": 0, "M2": 0, "floor": 0}
        n = 0
        for r in an.RS:
            m = r * rho_p
            tl_p = m * cost(a, P)
            lim = {"T1": m * cost(a, E), "M1raw": tl_p * m1raw, "M2": tl_p * k2}
            truth = r < 1
            for _ in range(DRAWS):
                e_run = {t: rnd.choice(cells[(b, t)][E])["cpu"] for t in tests_of(b)}
                p_run = {t: rnd.choice(cells[(b, t)][P])["cpu"] for t in tests_of(b)}
                for k, tl in lim.items():
                    res[k] += (max(e_run.values()) > tl) != truth
                res["floor"] += (max(p_run.values()) > tl_p) != truth
                n += 1
        rows.append({"pair": f"{prob}_{lang}", "rho_p": rho_p, "rho_e": rho_e, "k2": k2,
                     "R_A": cost(a, E) / cost(a, P), "R_B": cost(b, E) / cost(b, P),
                     **{k: v / n for k, v in res.items()}})

    print(f"{eid}: {len(rows)} (problem, language) pairs, reference A, judged B, {DRAWS} draws per r")
    print(f"{'pair':10s} {'rhoP':>6s} {'rhoE':>6s} {'|ln rhoE/rhoP|':>14s} {'R_A':>6s} {'R_B':>6s} {'k_M2':>6s}  "
          f"{'T1':>6s} {'M1raw':>6s} {'M2':>6s} {'floor':>6s}")
    for x in rows:
        print(f"{x['pair']:10s} {x['rho_p']:6.3f} {x['rho_e']:6.3f} {abs(math.log(x['rho_e'] / x['rho_p'])) * 100:13.1f}% "
              f"{x['R_A']:6.3f} {x['R_B']:6.3f} {x['k2']:6.3f}  {x['T1']:6.3f} {x['M1raw']:6.3f} {x['M2']:6.3f} {x['floor']:6.3f}")
    mean = {k: st.mean(x[k] for x in rows) for k in ("T1", "M1raw", "M2", "floor")}
    print("mean mis: " + "  ".join(f"{k}={v:.4f}" for k, v in mean.items()))
    shift = [abs(math.log(x["rho_e"] / x["rho_p"])) for x in rows]
    err2 = [abs(math.log(x["k2"] / x["R_B"])) for x in rows]
    print(f"median |ln rho_E/rho_P| (T1 error) {st.median(shift) * 100:.1f}%  vs median |ln k_M2/R_B| (M2 error) "
          f"{st.median(err2) * 100:.1f}%")

    print("\nHypotheses")
    d = [x["M2"] - x["T1"] for x in rows]
    lo, hi = an.boot_ci(d)
    print(f"HT1 mis(M2) - mis(T1): {st.mean(d):+.4f} [{lo:+.4f}, {hi:+.4f}] -> {'supported' if lo > 0 else 'not supported'}")
    print(f"HT2 mis_E(T1) <= 2 x P floor: {mean['T1']:.4f} vs {2 * mean['floor']:.4f} -> "
          f"{'supported' if mean['T1'] <= 2 * mean['floor'] else 'not supported'}")


if __name__ == "__main__":
    main()
