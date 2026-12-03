"""Offline replay: recompute verdicts from stored runs, without running anything.

For each (submission, test, profile) the runs are walked in recorded order. A policy consumes
runs until it decides; that is one judgement (trial). The next trial starts with the next
unused run, so trials are disjoint and a k-run policy yields ~n/k trials. A trial left
undecided when the sequence ends is dropped."""
from __future__ import annotations

import json
import statistics as st
import time
from collections import defaultdict

from ..core.models import JudgeContext, Problem, RunRecord
from ..core.problems import load_problem
from ..lang.registry import load_languages
from ..store.db import Store
from ..verdict.engine import OutOfRuns, judge_test
from ..verdict.policies import make_policy

MEASURES = ("cpu", "wall", "cycles", "instructions", "task_clock")


def policy_label(name: str, params: dict) -> str:
    keep = {k: v for k, v in params.items() if k not in ("tl_mode", "r")}
    return name + (":" + ",".join(f"{k}={v}" for k, v in sorted(keep.items())) if keep else "")


def group_runs(runs: list[RunRecord]) -> dict[tuple[str, str, str], list[RunRecord]]:
    g = defaultdict(list)
    for r in runs:
        g[(r.submission_id, r.test_id, r.profile)].append(r)
    for v in g.values():
        v.sort(key=lambda r: (r.order_idx, r.started_at))
    return g


def reference_medians(runs: list[RunRecord], ref_profile: str) -> dict[tuple[str, str], dict[str, float]]:
    """Median of every measure per (submission, test) over the reference profile's clean runs."""
    by = defaultdict(list)
    for r in runs:
        if r.profile == ref_profile and r.sandbox_status is None:
            by[(r.submission_id, r.test_id)].append(r)
    out = {}
    for k, rs in by.items():
        out[k] = {m: st.median(v) for m in MEASURES if (v := [x for r in rs if (x := r.measure(m)) is not None])}
    return out


def replay(store: Store, experiment_id: str, policies: list[tuple[str, dict]], profiles: list[str] | None = None,
           tl_mode: str = "abs", r_values: list[float] | None = None, ref_profile: str | None = None,
           persist: bool = False) -> list[dict]:
    runs = store.runs(experiment_id=experiment_id)
    if not runs:
        raise KeyError(f"no runs for experiment {experiment_id!r}")
    groups = group_runs(runs)
    langs = load_languages()
    subs = {s.id: s for s in store.submissions()}
    probs: dict[str, Problem] = {}
    refs = reference_medians(runs, ref_profile) if tl_mode == "rel" else {}
    r_list = r_values if tl_mode == "rel" else [None]
    rows = []
    for (sid, tid, prof), seq in sorted(groups.items()):
        if profiles and prof not in profiles:
            continue
        sub = subs[sid]
        prob = probs.setdefault(sub.problem_id, load_problem(sub.problem_id))
        test = next(t for t in prob.tests if t.id == tid)
        lang = langs[sub.language_id]
        for r in r_list:
            ctx = JudgeContext(prob, test, lang, prob.tl_ms / 1000, ref=refs.get((sid, tid)))
            if tl_mode == "rel" and ctx.ref is None:
                continue
            for name, params in policies:
                p = dict(params, tl_mode=tl_mode, **({"r": r} if r is not None else {}))
                pol = make_policy(name, p)
                label = policy_label(name, params)
                cur, trial = [0], 0

                def fetch(n):
                    got = seq[cur[0]:cur[0] + n]
                    cur[0] += len(got)
                    return got

                while cur[0] < len(seq):
                    try:
                        d, used = judge_test(pol, ctx, fetch, budget=len(seq))
                    except OutOfRuns:
                        break
                    rows.append({"policy": label, "policy_name": name, "policy_params_json": json.dumps(pol.params),
                                 "r": r, "submission_id": sid, "test_id": tid, "profile": prof, "lang": lang.id,
                                 "problem": prob.id, "experiment_id": experiment_id, "trial": trial, "verdict": d.verdict,
                                 "runs_used": len(used), "run_ids_json": json.dumps([u.run_id for u in used]),
                                 "tl_s": d.detail.get("threshold") if tl_mode == "rel" else ctx.tl_s,
                                 "confidence": d.confidence, "created_at": time.time(),
                                 "dirty_frac": sum(1 for u in used if (u.hw_after.get("limit_frac") or {}).get("PL1", 0) > 0.5) / len(used)})
                    trial += 1
    if persist:
        store.add_evaluations([dict(x, policy=x["policy"]) for x in rows])
    return rows
