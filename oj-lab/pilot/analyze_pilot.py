#!/usr/bin/env python3
"""Analysis of the pilot judging data, following the hypotheses pre-registered in oj_context.md section 12.

  python3 analyze_pilot.py r_pilot.jsonl

Definitions
  cell      = (submission, test, configuration); configuration B = turbo on, N = turbo off.
  p(r)      = share of runs of a cell whose measure exceeds TL = r * median(cell).
  rho(r)    = 2 p (1 - p): probability that two independent judgings give different verdicts.
  W90       = (q95 - q05) / median: relative width of the band where the verdict is uncertain.
Measures: cpu (isolate time), wall (isolate time-wall), cycles, instructions (perf inside the box).
"""
import json, random, statistics as st, sys
from collections import defaultdict

MEASURES = {"cpu": "iso_time_ms", "wall": "iso_wall_ms", "cycles": "cycles", "instr": "instructions"}
RS = (0.90, 0.95, 1.00, 1.05, 1.10)
LANGS = ("cpp", "java", "py")
rng = random.Random(0)

def q(xs, f):
    xs = sorted(xs); k = (len(xs) - 1) * f; lo = int(k); hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)

def rho(xs, r):
    tl = r * st.median(xs); p = sum(1 for x in xs if x > tl) / len(xs)
    return 2 * p * (1 - p)

def w90(xs): return (q(xs, .95) - q(xs, .05)) / st.median(xs)

def boot_mean_ci(xs, n=4000):
    ms = sorted(st.mean(rng.choices(xs, k=len(xs))) for _ in range(n))
    return ms[int(.025 * n)], ms[int(.975 * n)]

def main(path):
    rows = [json.loads(l) for l in open(path) if l.strip()]
    rows = [r for r in rows if "error" not in r and not r.get("fail") and r.get("correct") is not False]
    cells = defaultdict(list)
    for r in rows: cells[(r["sub"], r["test"], r["segment"])].append(r)
    lang = lambda sub: sub.split("_")[1]
    pairs = sorted({(s, t) for s, t, _ in cells})
    get = lambda c, m: [r[MEASURES[m]] for r in cells[c] if r.get(MEASURES[m])]

    print(f"{len(rows)} runs, {len(cells)} cells, {len(pairs)} (submission, test) pairs\n")

    # ---------------- H1: B vs N, rho near the threshold and W90 (cpu time)
    print("H1  Verdict instability, turbo on (B) vs off (N), measure = cpu time")
    print(f"    {'lang':5s} {'n':>3s}  {'W90 B':>7s} {'W90 N':>7s}   " + "  ".join(f"rho@{r:.2f} B/N" for r in (0.95, 1.05)))
    for L in LANGS + ("all",):
        ps = [p for p in pairs if L == "all" or lang(p[0]) == L]
        wb = [w90(get((*p, "B"), "cpu")) for p in ps]; wn = [w90(get((*p, "N"), "cpu")) for p in ps]
        rb = {r: st.mean(rho(get((*p, "B"), "cpu"), r) for p in ps) for r in (0.95, 1.05)}
        rn = {r: st.mean(rho(get((*p, "N"), "cpu"), r) for p in ps) for r in (0.95, 1.05)}
        print(f"    {L:5s} {len(ps):3d}  {st.median(wb)*100:6.1f}% {st.median(wn)*100:6.1f}%   " +
              "  ".join(f"{rb[r]:.3f}/{rn[r]:.3f}   " for r in (0.95, 1.05)))
    d = [w90(get((*p, "B"), "cpu")) - w90(get((*p, "N"), "cpu")) for p in pairs]
    lo, hi = boot_mean_ci(d)
    print(f"    paired W90(B) - W90(N): mean {st.mean(d)*100:+.1f} points, 95% CI [{lo*100:+.1f}, {hi*100:+.1f}], B wider in {sum(x > 0 for x in d)}/{len(d)} pairs")
    print("    rho(r) per r, mean over all pairs:  " + "  ".join(
        f"r={r:.2f}: B {st.mean(rho(get((*p,'B'),'cpu'), r) for p in pairs):.3f} N {st.mean(rho(get((*p,'N'),'cpu'), r) for p in pairs):.3f}" for r in RS))

    # ---------------- H2: wrongful TLE caused by PL1, by language
    print("\nH2  PL1 slowdown and wrongful TLE in B, reference = runs of the same cell with PL1 < 5% (start of segment)")
    print("    TL = 1.05 x reference median (submission at 95% of TL); wrongful TLE = PL1-on run (PL1 >= 50%) above TL")
    print(f"    {'lang':5s} {'pairs':>5s} {'slowdown med':>12s} {'[min, max]':>16s} {'wrongful TLE':>13s}")
    for L in LANGS:
        sl, tle, nrun, np_ = [], 0, 0, 0
        for p in pairs:
            if lang(p[0]) != L: continue
            c = cells[(*p, "B")]
            free = [r["iso_time_ms"] for r in c if r["during"].get("limit_frac", {}).get("PL1", 0) < 0.05]
            on = [r["iso_time_ms"] for r in c if r["during"].get("limit_frac", {}).get("PL1", 0) >= 0.5]
            if len(free) < 3 or not on: continue
            ref = st.median(free); np_ += 1
            sl.append(st.median(on) / ref); tle += sum(1 for x in on if x > 1.05 * ref); nrun += len(on)
        print(f"    {L:5s} {np_:5d} {(st.median(sl)-1)*100:+11.1f}% [{(min(sl)-1)*100:+5.1f}%, {(max(sl)-1)*100:+5.1f}%] {tle:5d}/{nrun:<4d} {tle/nrun*100:4.0f}%")

    # ---------------- H3: which measure gives the narrowest band, by language and configuration
    print("\nH3  Median W90 by measure (narrower = more stable verdicts)")
    print(f"    {'lang':5s} {'cfg':3s} " + " ".join(f"{m:>8s}" for m in MEASURES) + "   rho@1.05 instr")
    for L in LANGS:
        for cfg in "BN":
            ps = [p for p in pairs if lang(p[0]) == L]
            ws = {m: st.median(w90(get((*p, cfg), m)) for p in ps) for m in MEASURES}
            ri = st.mean(rho(get((*p, cfg), "instr"), 1.05) for p in ps)
            print(f"    {L:5s} {cfg:3s} " + " ".join(f"{ws[m]*100:7.2f}%" for m in MEASURES) + f"   {ri:.3f}")

    # ---------------- H4: language ratios calibrated in B, applied in N
    print("\nH4  Position relative to TL when the TL is scaled from the C++ variant-A time of the same problem and test")
    print("    shift = (t_lang / t_cppA) in N  /  (t_lang / t_cppA) in B ; >1 = closer to TLE after turning turbo off")
    print(f"    {'submission':12s} " + " ".join(f"{t:>8s}" for t in ("t1", "t2")))
    shifts = defaultdict(list)
    for s in sorted({p[0] for p in pairs}, key=lambda s: (s.split("_")[0], LANGS.index(lang(s)), s)):
        if s.endswith("cpp_A"): continue
        out = []
        for t in ("t1", "t2"):
            ref = s.split("_")[0] + "_cpp_A"
            m = lambda sub, cfg: st.median(get((sub, t, cfg), "cpu"))
            sh = (m(s, "N") / m(ref, "N")) / (m(s, "B") / m(ref, "B"))
            shifts[lang(s)].append(sh); out.append(sh)
        print(f"    {s:12s} " + " ".join(f"{x:8.3f}" for x in out))
    for L in LANGS:
        xs = shifts[L]
        print(f"    {L:5s}: median shift {st.median(xs):.3f}, range [{min(xs):.3f}, {max(xs):.3f}], |shift-1| > 5% in {sum(abs(x-1) > .05 for x in xs)}/{len(xs)}")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "r_pilot.jsonl")
