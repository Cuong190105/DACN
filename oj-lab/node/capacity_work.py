"""Capacity of adding E-core workers, counted in judging WORK instead of jobs (descriptive, written after node-stress-2).

    python3 capacity_work.py            (OJ_DB=path overrides the database)

Not a hypothesis test; no threshold is chosen from it. Same data and conventions as the cost part of analyze_stress.py:
node-pe-2 + node-pe-3, realistic limit TL_P = 2 x cost_P(A of the pair), TL_E = k x TL_P (k of that run), one random run
per test, stop at the first failing test (profile contest: stop_on_fail), r_min = 1.150 from node-stress-2.
New here: each judgement is charged the CPU time it actually uses, a TLE test being killed at
1.1 x TL + 0.2 s (profile contest: sandbox_time_factor, sandbox_time_pad_s).

Model. A share x of submissions goes to E workers, the rest to P workers. Per submission sent to E: W_E = E work,
S = P work saved (submissions finalised on E), R = P work still needed (routed); W_P = P work of a submission judged on P.
Throughput is the largest rate that keeps both pools within capacity:
    G = min( 1 + (n_E / n_P) x S / W_E ,  W_P / R )
The first term is E saturated (x < 1); the second is every submission sent to E and P busy with the routed work only.
With equal job costs and W_E = k_eff W_P the first term is the job-count formula 1 + (1 - f) n_E / (k_eff n_P).

Two populations:
  (a) the pairs as measured (AC and TLE only: screening routes everything, G = 1);
  (b) a verdict mix: AC 53.6%, TLE 5%, other rejections (WA/RE/MLE/OLE/CE) 41.4% (CodeNet shares, as in the report).
      AC jobs are drawn from pair submissions that are AC at the limit, TLE jobs from those that are TLE; a rejected job
      costs beta x an AC job on either core (it stops at its first wrong test) and is final on E under every rule.
      beta is not measured: it is swept.
"""
from __future__ import annotations

import random
import statistics as st

import analyze_node as an
from analyze_confirm_node import E, P
from analyze_stress import DELTA, K_EFF, MACHINES, kfactor, medians, open_db

R_MIN = 1.150                 # node-stress-2, registered suite (oj_context.md 15.14)
KILL_FACTOR, KILL_PAD = 1.1, 0.2
DRAWS = 2000
MIX = {"AC": 0.536, "TLE": 0.05}
MIX["REJ"] = 1 - MIX["AC"] - MIX["TLE"]
BETAS = (0.1, 0.2, 0.4, 0.7, 1.0)
RULES = ("one-sided", "r_min", "screen")


def judge_work(runs_by_test, tl, rnd):
    """(tle, ratios, cpu charged) for one judgement: one random run per test, stop at the first TLE."""
    ratios, work = [], 0.0
    for t in runs_by_test:
        x = rnd.choice(t)
        ratios.append(x / tl)
        if x > tl:
            return True, ratios, work + min(x, KILL_FACTOR * tl + KILL_PAD)
        work += x
    return False, ratios, work


def final_on_e(rule, tle_e, ratios, thr):
    if rule == "screen" or tle_e:
        return False
    return all(x < (1 - DELTA if rule == "one-sided" else thr) for x in ratios)


def submissions(db):
    """Per submission of node-pe-2/3: truth at the realistic limit and the mean work terms under each rule."""
    out = []
    for eid in ("node-pe-2", "node-pe-3"):
        runs, _ = an.load(db, eid, P, E, 0)
        cells = {c: v for c, v in runs.items() if v[P] and v[E]}
        med = medians(cells)
        _, k = kfactor(med)
        thr = min(1.0, R_MIN / k)
        subs = sorted({s for s, _ in cells if an.prob_of(s) != "canary"})
        tests = {s: sorted(c for c in cells if c[0] == s) for s in subs}
        rnd = random.Random(11)
        for s in subs:
            a = s[:-1] + "A"
            if a not in tests:
                continue
            tl = 2 * max(med[c][0] for c in tests[a])
            e_runs = [[r["cpu"] for r in cells[c][E]] for c in tests[s]]
            p_runs = [[r["cpu"] for r in cells[c][P]] for c in tests[s]]
            acc = {"WP": 0.0, "WE": 0.0, **{f"S_{r}": 0.0 for r in RULES}, **{f"n_{r}": 0 for r in RULES}}
            for _ in range(DRAWS):
                tle_e, ratios, w_e = judge_work(e_runs, tl * k, rnd)
                _, _, w_p = judge_work(p_runs, tl, rnd)
                acc["WE"] += w_e
                acc["WP"] += w_p
                for r in RULES:
                    fin = final_on_e(r, tle_e, ratios, thr)
                    acc[f"S_{r}"] += w_p * fin
                    acc[f"n_{r}"] += fin
            m = {x: v / DRAWS for x, v in acc.items()}
            m.update(eid=eid, sub=s, truth="TLE" if max(med[c][0] for c in tests[s]) > tl else "AC")
            out.append(m)
    return out


def g(n_p, n_e, wp, we, s):
    r = wp - s
    return min(1 + n_e / n_p * s / we, wp / r if r > 1e-12 else float("inf"))


def mean_terms(subs):
    return {x: st.mean(m[x] for m in subs) for x in ("WP", "WE", *(f"S_{r}" for r in RULES), *(f"n_{r}" for r in RULES))}


def main():
    db = open_db()
    subs = submissions(db)
    print(f"{len(subs)} pair submissions (node-pe-2 + node-pe-3): "
          f"{sum(m['truth'] == 'AC' for m in subs)} AC, {sum(m['truth'] == 'TLE' for m in subs)} TLE at TL_P = 2 x cost_P(A)")

    print("\n(a) pairs as measured: job count vs work")
    for eid in ("node-pe-2", "node-pe-3", None):
        part = [m for m in subs if eid is None or m["eid"] == eid]
        t = mean_terms(part)
        print(f"  {eid or 'pooled':9s} W_E/W_P = {t['WE'] / t['WP']:.3f} (k_eff for jobs: {K_EFF})")
        for rule in ("one-sided", "r_min"):
            f = 1 - t[f"n_{rule}"]
            w_saved = t[f"S_{rule}"] / t["WP"]
            row = "  ".join(f"{m} jobs {1 + (1 - f) * n_e / (K_EFF * n_p):.2f} work {g(n_p, n_e, t['WP'], t['WE'], t[f'S_{rule}']):.2f}"
                            for m, n_p, n_e in MACHINES)
            print(f"    {rule:9s} f {f:.3f}, share of P work saved {w_saved:.3f} | {row}")

    ac = mean_terms([m for m in subs if m["truth"] == "AC"])
    tle = mean_terms([m for m in subs if m["truth"] == "TLE"])
    print(f"\n(b) verdict mix AC {MIX['AC']:.3f} / TLE {MIX['TLE']:.3f} / other rejections {MIX['REJ']:.3f}; "
          f"a rejected job costs beta x an AC job")
    print(f"  per AC job: W_P {ac['WP']:.3f} s, W_E {ac['WE']:.3f} s; per TLE job: W_P {tle['WP']:.3f} s, W_E {tle['WE']:.3f} s")
    print(f"  {'beta':>5s} {'rule':9s} {'w_rej':>6s} " + "  ".join(f"{m:>18s}" for m, _, _ in MACHINES))
    print(f"  {'':5s} {'':9s} {'':6s} " + "  ".join(f"{'jobs':>8s} {'work':>9s}" for _ in MACHINES))
    for beta in BETAS:
        wp = MIX["AC"] * ac["WP"] + MIX["TLE"] * tle["WP"] + MIX["REJ"] * beta * ac["WP"]
        we = MIX["AC"] * ac["WE"] + MIX["TLE"] * tle["WE"] + MIX["REJ"] * beta * ac["WE"]
        w_rej = MIX["REJ"] * beta * ac["WP"] / wp
        for rule in RULES:
            s = MIX["AC"] * ac[f"S_{rule}"] + MIX["TLE"] * tle[f"S_{rule}"] + MIX["REJ"] * beta * ac["WP"]
            f = 1 - (MIX["AC"] * ac[f"n_{rule}"] + MIX["TLE"] * tle[f"n_{rule}"] + MIX["REJ"])
            print(f"  {beta:5.1f} {rule:9s} {w_rej:6.3f} " + "  ".join(
                f"{1 + (1 - f) * n_e / (K_EFF * n_p):8.2f} {g(n_p, n_e, wp, we, s):9.2f}" for _, n_p, n_e in MACHINES))
    print("\nG = min(1 + (n_E/n_P) S/W_E, W_P/R); 'jobs' = 1 + (1 - f) n_E / (k_eff n_P) with k_eff = 2.0.")


if __name__ == "__main__":
    main()
