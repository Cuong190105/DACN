"""Post-hoc DESCRIPTIVE statistics for node-stress-2, written AFTER the data (oj_context.md 15.14, review of 10/12).

    python3 describe_stress.py [node-stress-2] [--boot N]      (OJ_DB=path overrides the database)

Not a hypothesis test and not used to choose any threshold. Prints:
  1. when the experiment ran (first and last started_at in the DB), so "registered before measured" can be checked
     against the commit time of the registration (git log -- oj_context.md oj-lab/node/analyze_stress.py);
  2. per cell: E/P of median cpu time, E/P of median cycles, and the grid-free width of the lenient-AC window
       w = max(0, 1 - R / theta),  theta = k (1 - delta) for the one-sided rule, theta = r_min for the fixed rule,
     i.e. the share of TL_P values below cost_P where the rule finalises AC on E although P would give TLE
     (a test judged alone, medians only, no run-to-run noise);
  3. bootstrap 95% intervals (runs resampled within each cell and node; k and r_min recomputed in every resample).
     The resampling unit is ONE RUN: the 16 runs of a cell on a node are treated as independent, but they share the
     machine state of one session, so the interval only describes run-to-run noise within this session (not between
     sessions or machines). Here it is close to the 1 ms resolution of cpu_s;
  4. as a check on drift within the session, the range of E/P over time segments: median of the 4 runs of a cell in each
     segment, every E segment paired with every P segment (8 segments of 92 runs, ABBA BAAB, node_stress1.yaml).
Same exclusions as analyze_stress.py (failed runs, runs not on performance/AC power).
"""
from __future__ import annotations

import json
import math
import random
import statistics as st
import sys
from datetime import datetime

import analyze_node as an
from analyze_confirm_node import E, P
from analyze_stress import DELTA, HOLDOUT, name, open_db


SEGMENT_RUNS = 92          # 23 cells x 4 runs per segment (node_stress1.yaml); checked below: one profile per segment


def load(db, eid):
    q = ("SELECT submission_id, test_id, profile, cpu_s, cycles, hw_before_json, sandbox_status, checker_ok, order_idx "
         "FROM runs WHERE experiment_id=? AND profile IN (?,?)")
    cells, seg_prof = {}, {}
    for sid, tid, prof, cpu, cyc, hb, status, ok, order in db.execute(q, (eid, P, E)):
        seg = order // SEGMENT_RUNS
        if seg_prof.setdefault(seg, prof) != prof:
            sys.exit(f"segment {seg} mixes profiles: SEGMENT_RUNS does not match {eid}")
        h = json.loads(hb or "{}")
        if status or ok == 0 or not cpu or h.get("platform_profile") not in (None, "performance") \
                or h.get("ac_online") == 0:
            continue
        cells.setdefault((sid, tid), {P: [], E: []})[prof].append((cpu, cyc, seg))
    return {c: v for c, v in cells.items() if v[P] and v[E]}


def segment_range(v):
    """(min, max) of E/P over every (E segment, P segment) pair, each side the median of that segment's runs."""
    med = {}
    for side in (P, E):
        by = {}
        for cpu, _, seg in v[side]:
            by.setdefault(seg, []).append(cpu)
        med[side] = [st.median(x) for x in by.values()]
    ratios = [e / p for e in med[E] for p in med[P]]
    return min(ratios), max(ratios)


def stats(cells):
    """E/P per cell, k, r_min (registered suite) from one set of runs."""
    R = {c: st.median(x[0] for x in v[E]) / st.median(x[0] for x in v[P]) for c, v in cells.items()}
    can = [R[(c, "canary/t1")] for c in an.CANARIES]
    k = math.exp(st.mean(math.log(x) for x in can))
    r_min = min(can + [R[c] for c in cells if c[0] == "xc_cpp_A"])
    return R, k, r_min


def widths(R, k, r_min):
    return {c: (max(0.0, 1 - r / (k * (1 - DELTA))), max(0.0, 1 - r / r_min)) for c, r in R.items()}


def ci(xs):
    xs = sorted(xs)
    return xs[int(0.025 * len(xs))], xs[int(0.975 * len(xs)) - 1]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    eid = args[0] if args else "node-stress-2"
    boot = int(sys.argv[sys.argv.index("--boot") + 1]) if "--boot" in sys.argv else 2000
    db = open_db()
    t0, t1, n = db.execute("SELECT min(started_at), max(started_at), count(*) FROM runs WHERE experiment_id=?",
                           (eid,)).fetchone()
    fmt = lambda t: datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")
    print(f"{eid}: {n} runs in the DB, first started_at {fmt(t0)}, last {fmt(t1)}")
    cells = load(db, eid)
    if not cells:
        sys.exit(f"no runs for {eid}")
    R, k, r_min = stats(cells)
    W = widths(R, k, r_min)
    rnd = random.Random(7)
    bs = {c: [] for c in cells}
    bk, br = [], []
    for _ in range(boot):
        res = {c: {s: [rnd.choice(v[s]) for _ in v[s]] for s in (P, E)} for c, v in cells.items()}
        Rb, kb, rb = stats(res)
        Wb = widths(Rb, kb, rb)
        bk.append(kb)
        br.append(rb)
        for c in cells:
            bs[c].append((Rb[c], *Wb[c]))
    print(f"k {k:.3f} [{ci(bk)[0]:.3f}; {ci(bk)[1]:.3f}]   r_min {r_min:.4f} [{ci(br)[0]:.4f}; {ci(br)[1]:.4f}]"
          f"   (bootstrap {boot}, 95%)")
    print(f"theta: one-sided k(1 - {DELTA}) = {k * (1 - DELTA):.4f}; fixed r_min = {r_min:.4f}")
    print("\nw = width of the lenient-AC window below cost_P (share of TL_P), point [95% CI]; cyc = E/P of median cycles")
    print(f"{'cell':9s} {'E/P':>7s} {'95% CI (runs)':>17s} {'segments':>15s} {'cyc':>6s}  {'w one-sided':>22s}  "
          f"{'w fixed':>22s}")
    order = sorted(cells, key=lambda c: (c[0] in HOLDOUT, c[0].startswith("xc"), an.prob_of(c[0]), c[1]))
    for c in order:
        cyc = st.median(x[1] for x in cells[c][E]) / st.median(x[1] for x in cells[c][P])
        r_lo, r_hi = ci([b[0] for b in bs[c]])
        o_lo, o_hi = ci([b[1] for b in bs[c]])
        f_lo, f_hi = ci([b[2] for b in bs[c]])
        label = c[0].replace("canary_", "can_") if c[0] in an.CANARIES else name(c)
        s_lo, s_hi = segment_range(cells[c])
        print(f"{label:9s} {R[c]:7.4f} [{r_lo:.4f}; {r_hi:.4f}] {s_lo:7.4f}-{s_hi:.4f} {cyc:6.3f}  "
              f"{W[c][0]:6.3f} [{o_lo:.3f}; {o_hi:.3f}]  {W[c][1]:6.3f} [{f_lo:.3f}; {f_hi:.3f}]")
    print("\nHypothetical pure pointer chase (p = *p) at E/P 0.86 / 1.08 (not measured): "
          + "; ".join(f"{r}: w one-sided {max(0, 1 - r / (k * (1 - DELTA))):.3f}, fixed {max(0, 1 - r / r_min):.3f}"
                      for r in (0.86, 1.08)))


if __name__ == "__main__":
    main()
