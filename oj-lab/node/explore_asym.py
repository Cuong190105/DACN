"""EXPLORATORY (not registered, written after seeing node-pe-2): asymmetric routing on a slower node type:
re-decide on P every TLE on E, and every AC with a judged test at ratio >= 1 - delta. Same simulation as
analyze_confirm_node.py. Run on node-pe-1 and node-pe-2."""
import math, random, statistics as st, sqlite3, sys
import analyze_node as an
from analyze_confirm_node import judge, P, E, DRAWS
for eid in ("node-pe-1", "node-pe-2"):
    db = sqlite3.connect(an.os.path.join(an.os.path.dirname(an.os.path.abspath(an.__file__)), "../../oj/data/oj.sqlite"))
    runs, _ = an.load(db, eid, P, E, 0)
    cells = {c: v for c, v in runs.items() if v[P] and v[E]}
    med = {c: (st.median(r["cpu"] for r in v[P]), st.median(r["cpu"] for r in v[E])) for c, v in cells.items()}
    k = math.exp(st.mean(math.log(med[(c, "canary/t1")][1] / med[(c, "canary/t1")][0]) for c in an.CANARIES))
    subs = sorted({s for s, _ in cells if an.prob_of(s) != "canary"})
    tests = {s: sorted(t for (x, t) in cells if x == s) for s in subs}
    rnd = random.Random(1)
    print(f"{eid}  k {k:.3f}   delta  mis(asym)  routed   floor")
    for d in (0.1, 0.2, 0.3):
        mis = rt = fl = n = 0
        per = []
        for s in subs:
            e_runs = [[r["cpu"] for r in cells[(s, t)][E]] for t in tests[s]]
            p_runs = [[r["cpu"] for r in cells[(s, t)][P]] for t in tests[s]]
            cost = max(med[(s, t)][0] for t in tests[s])
            m0 = n0 = 0
            for r in an.RS:
                tl = r * cost
                for _ in range(DRAWS):
                    tle_e, ratios = judge(e_runs, tl * k, rnd)
                    tle_p, _ = judge(p_runs, tl, rnd)
                    near = tle_e or any(x >= 1 - d for x in ratios)
                    v = tle_p if near else tle_e
                    m0 += v != (r < 1); n0 += 1; rt += near; fl += tle_p != (r < 1)
            per.append(m0 / n0); n += n0
        print(f"{'':16s} {d:5.2f}  {st.mean(per):9.4f}  {rt / n:6.2f}  {fl / n:6.4f}")
