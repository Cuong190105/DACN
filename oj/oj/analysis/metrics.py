"""Fairness metrics over replayed judgements (rows from experiments.replay).

ρ (flip rate) of a (submission, test): p = share of TLE judgements, ρ = 2p(1-p) = probability
that two judgements of the same submission disagree.
Misjudgement: a judgement that differs from the oracle class. With tl_mode=rel the oracle is
given by r (r < 1-band: should_tle, r > 1+band: should_pass, else borderline, excluded).
With tl_mode=abs it is the reference-profile median CPU time vs TL (x language multiplier
for policies with lang_mult)."""
from __future__ import annotations

import random
import statistics as st
from collections import defaultdict


def oracle_rel(r: float, band: float = 0.02) -> str:
    if r < 1 - band:
        return "should_tle"
    if r > 1 + band:
        return "should_pass"
    return "borderline"


def oracle_abs(ref_cpu: float | None, tl_s: float, band: float = 0.02) -> str | None:
    if ref_cpu is None:
        return None
    return oracle_rel(tl_s / ref_cpu, band)


def wrong(verdict: str, cls: str) -> bool | None:
    if cls == "should_pass":
        return verdict == "TLE"
    if cls == "should_tle":
        return verdict == "AC"
    return None


def per_case(rows: list[dict], oracle: dict | None = None, band: float = 0.02) -> list[dict]:
    """One line per (policy, r, profile, submission, test).
    `oracle` (abs mode): {(sub, test): reference median cpu_s}."""
    g = defaultdict(list)
    for x in rows:
        if x["verdict"] in ("AC", "TLE"):
            g[(x["policy"], x["r"], x["profile"], x["submission_id"], x["test_id"])].append(x)
    out = []
    for (pol, r, prof, sid, tid), xs in sorted(g.items(), key=lambda kv: tuple(str(k) for k in kv[0])):
        p = sum(1 for x in xs if x["verdict"] == "TLE") / len(xs)
        if r is not None:
            cls = oracle_rel(r, band)
        else:
            cls = oracle_abs((oracle or {}).get((sid, tid)), xs[0]["tl_s"], band)
        w = [wrong(x["verdict"], cls) for x in xs] if cls else []
        w = [v for v in w if v is not None]
        out.append({"policy": pol, "r": r, "profile": prof, "submission_id": sid, "test_id": tid, "lang": xs[0]["lang"],
                    "n": len(xs), "p_tle": p, "rho": 2 * p * (1 - p), "runs": st.mean(x["runs_used"] for x in xs),
                    "cls": cls, "mis": st.mean(w) if w else None})
    return out


def bootstrap_ci(vals: list[float], n_boot: int = 2000, alpha: float = 0.05, seed: int = 0) -> tuple[float, float]:
    """Percentile CI of the mean, resampling cases (submission x test) as clusters."""
    if len(vals) < 2:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    ms = sorted(st.mean(rng.choices(vals, k=len(vals))) for _ in range(n_boot))
    return ms[int(n_boot * alpha / 2)], ms[int(n_boot * (1 - alpha / 2)) - 1]


def summarize(cases: list[dict], by=("policy", "r", "profile", "lang")) -> list[dict]:
    g = defaultdict(list)
    for c in cases:
        g[tuple(c[k] for k in by)].append(c)
    out = []
    for key, cs in sorted(g.items(), key=lambda kv: tuple(str(k) for k in kv[0])):
        rho = [c["rho"] for c in cs]
        mis = [c["mis"] for c in cs if c["mis"] is not None]
        out.append({**dict(zip(by, key)), "cases": len(cs), "rho": st.mean(rho), "rho_ci": bootstrap_ci(rho),
                    "mis": st.mean(mis) if mis else None, "mis_ci": bootstrap_ci(mis) if mis else None,
                    "runs": st.mean(c["runs"] for c in cs)})
    return out


def lang_gap(summary: list[dict], metric: str = "mis") -> dict:
    """Max - min of a metric across languages, per (policy, r, profile): the group-fairness gap."""
    g = defaultdict(dict)
    for s in summary:
        if s.get(metric) is not None:
            g[(s["policy"], s["r"], s["profile"])][s["lang"]] = s[metric]
    return {k: max(v.values()) - min(v.values()) for k, v in g.items() if len(v) > 1}
