"""EXPLORATORY (not registered): judge on E with a predicted factor k; if the E time is within +-delta of the
scaled limit, rejudge once on P (a random P run of the same cell). mis and share of runs sent to P."""
import math, random, statistics as st, sqlite3, sys
sys.argv = [sys.argv[0], "node-pe-1"]
import analyze_node as an
db = sqlite3.connect(an.os.path.join(an.os.path.dirname(an.__file__), "../../oj/data/oj.sqlite"))
runs, _ = an.load(db, "node-pe-1", "node_p", "node_e", 0)
cells = {c: v for c, v in runs.items() if v["node_p"] and v["node_e"]}
med = {c: (st.median(r["cpu"] for r in v["node_p"]), st.median(r["cpu"] for r in v["node_e"])) for c, v in cells.items()}
R = {c: m[1] / m[0] for c, m in med.items()}
ev = sorted(c for c in cells if an.prob_of(c[0]) != "canary")
can = [R[(c, "canary/t1")] for c in an.CANARIES]
m1raw = math.exp(st.mean(math.log(x) for x in can))
def m2(c):
    xs = [math.log(R[d]) for d in ev if an.prob_of(d[0]) != an.prob_of(c[0]) and an.lang_of(d[0]) == an.lang_of(c[0])]
    return math.exp(st.mean(xs))
rnd = random.Random(1)
print(f"{'k':6s} {'delta':>5s} {'mis':>7s} {'to P':>6s}")
for name, kf in (("M1raw", lambda c: m1raw), ("M2", m2)):
    for delta in (0.0, 0.10, 0.20, 0.30, 0.40):
        wrong = n = sent = 0
        for c in ev:
            k = kf(c)
            for r in an.RS:
                tl = r * med[c][0]
                for run in cells[c]["node_e"]:
                    x = run["cpu"] / (tl * k)
                    if abs(x - 1) < delta:
                        sent += 1
                        tle = rnd.choice(cells[c]["node_p"])["cpu"] > tl
                    else:
                        tle = x > 1
                    wrong += tle != (r < 1); n += 1
        print(f"{name:6s} {delta:5.2f} {wrong / n:7.4f} {sent / n:6.2f}")
